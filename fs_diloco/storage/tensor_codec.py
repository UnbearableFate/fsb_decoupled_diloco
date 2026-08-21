"""Identity-bound safetensors codecs for protocol updates and checkpoints."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import torch
from safetensors.torch import save

from ..modeling.outer_optim import state_from_tensors, state_to_tensors
from ..modeling.param_index import flat_to_named_tensors, load_flat_into_model
from ..protocol.proposal import FullUpdateProposalV2
from .atomic_io import ImmutablePublication, publish_immutable_bytes
from .object_store import (
    decode_safetensors_bytes,
    read_verified_artifact_bytes,
    tensor_schema_sha256,
)
from .tensor_identity import tensor_content_sha256


def dtype_from_name(name: str) -> torch.dtype:
    """Decode the exact floating-point dtype names allowed by the protocol."""

    mapping = {
        "float32": torch.float32,
        "bfloat16": torch.bfloat16,
    }
    if name not in mapping:
        raise ValueError(f"unsupported tensor dtype: {name}")
    return mapping[name]


def publish_safetensors_immutable(
    path: str | Path,
    tensors: dict[str, torch.Tensor],
    *,
    metadata: dict[str, str] | None = None,
) -> ImmutablePublication:
    """Publish one create-no-replace safetensors object from contiguous CPU tensors."""

    cpu_tensors = {key: value.detach().cpu().contiguous() for key, value in tensors.items()}
    return publish_immutable_bytes(path, save(cpu_tensors, metadata=metadata))


def encode_global_weights(
    theta: torch.Tensor,
    param_index: dict[str, Any],
    *,
    dtype: torch.dtype | None = None,
) -> tuple[bytes, str]:
    """Serialize deterministic weight bytes and their exact flat-theta identity."""

    published = theta.detach().cpu().contiguous()
    if dtype is not None:
        published = published.to(dtype=dtype)
    theta_sha256 = tensor_content_sha256(published)
    named_tensors = flat_to_named_tensors(published, param_index)
    payload = save(
        named_tensors,
        metadata={
            "fs_diloco_theta_sha256": theta_sha256,
            "fs_diloco_theta_order": json.dumps(list(named_tensors), separators=(",", ":")),
        },
    )
    return payload, theta_sha256


def encode_outer_state(
    state: dict[str, torch.Tensor],
    *,
    theta_sha256: str,
    dtype: torch.dtype | None = None,
) -> bytes:
    """Serialize optimizer-only state bound to the separately published theta."""

    if len(theta_sha256) != 64 or any(
        character not in "0123456789abcdef" for character in theta_sha256
    ):
        raise ValueError("theta_sha256 must be a lowercase SHA-256 digest")
    return save(
        state_to_tensors(state, dtype=dtype),
        metadata={"fs_diloco_theta_sha256": theta_sha256},
    )


def load_update_vector(
    run_root: str | Path,
    proposal: FullUpdateProposalV2,
    *,
    device: str | torch.device = "cpu",
    dtype: torch.dtype = torch.float32,
) -> torch.Tensor:
    """Load the exact finite update bytes accepted for one proposal."""

    tensors, _metadata = _load_verified_tensors(
        run_root,
        proposal.payload_relative_path,
        expected_size=proposal.payload_size,
        expected_sha256=proposal.payload_sha256,
    )
    if set(tensors) != {"local_params"}:
        raise ValueError("update artifact must contain only local_params")
    tensor = tensors["local_params"]
    tensor_dtype = _protocol_dtype_name(tensor.dtype)
    schema = tensor_schema_sha256(
        [{"key": "local_params", "dtype": tensor_dtype, "shape": list(tensor.shape)}]
    )
    if schema != proposal.tensor_schema_sha256:
        raise ValueError("update tensor schema does not match the accepted proposal")
    if tensor_dtype != proposal.tensor_dtype:
        raise ValueError("update tensor dtype does not match the accepted proposal")
    if int(tensor.numel()) != proposal.tensor_numel:
        raise ValueError("update tensor size does not match the accepted proposal")
    if not bool(torch.isfinite(tensor).all().item()):
        raise ValueError("update tensor contains non-finite values")
    return tensor.detach().to(device=device, dtype=dtype)


def load_global_weights_flat(
    run_root: str | Path,
    relative_path: str,
    param_index: dict[str, Any],
    *,
    expected_size: int,
    expected_sha256: str,
    expected_theta_sha256: str,
    device: str | torch.device = "cpu",
    dtype: torch.dtype = torch.float32,
) -> torch.Tensor:
    """Load one exact committed weight artifact as a validated flat tensor."""

    tensors, metadata = _load_verified_tensors(
        run_root,
        relative_path,
        expected_size=expected_size,
        expected_sha256=expected_sha256,
    )
    theta = _validated_global_theta(
        tensors,
        metadata,
        param_index,
        expected_theta_sha256=expected_theta_sha256,
        device=device,
        dtype=dtype,
    )
    return theta


@torch.no_grad()
def load_global_weights_into_model(
    run_root: str | Path,
    relative_path: str,
    model: torch.nn.Module,
    param_index: dict[str, Any],
    *,
    expected_size: int,
    expected_sha256: str,
    expected_theta_sha256: str,
) -> None:
    """Validate one committed weight identity before replacing model parameters."""

    tensors, metadata = _load_verified_tensors(
        run_root,
        relative_path,
        expected_size=expected_size,
        expected_sha256=expected_sha256,
    )
    reference_param = next(model.parameters(), None)
    if reference_param is None:
        raise ValueError("global weights cannot be loaded into a parameterless model")
    theta = _validated_global_theta(
        tensors,
        metadata,
        param_index,
        expected_theta_sha256=expected_theta_sha256,
        device=reference_param.device,
        dtype=reference_param.dtype,
    )
    load_flat_into_model(model, theta, param_index)


def load_outer_state(
    run_root: str | Path,
    relative_path: str,
    *,
    expected_size: int,
    expected_sha256: str,
    expected_theta_sha256: str,
    device: str | torch.device = "cpu",
    dtype: torch.dtype | None = None,
) -> dict[str, torch.Tensor]:
    """Load optimizer-only state bound to the committed weight identity."""

    tensors, metadata = _load_verified_tensors(
        run_root,
        relative_path,
        expected_size=expected_size,
        expected_sha256=expected_sha256,
    )
    if metadata.get("fs_diloco_theta_sha256") != expected_theta_sha256:
        raise ValueError("outer-state metadata does not match committed theta identity")
    return state_from_tensors(tensors, device=device, dtype=dtype)


def _load_verified_tensors(
    run_root: str | Path,
    relative_path: str,
    *,
    expected_size: int,
    expected_sha256: str,
) -> tuple[dict[str, torch.Tensor], dict[str, str]]:
    """Deserialize a verified in-memory snapshot after one artifact read."""

    payload = read_verified_artifact_bytes(
        run_root,
        relative_path,
        expected_size=expected_size,
        expected_sha256=expected_sha256,
    )
    return decode_safetensors_bytes(payload)


def _validated_global_theta(
    tensors: dict[str, torch.Tensor],
    metadata: dict[str, str],
    param_index: dict[str, Any],
    *,
    expected_theta_sha256: str,
    device: str | torch.device,
    dtype: torch.dtype,
) -> torch.Tensor:
    """Copy schema-valid named weights directly into one target flat tensor."""

    expected_names = tuple(str(entry["name"]) for entry in param_index["params"])
    try:
        stored_order = json.loads(metadata["fs_diloco_theta_order"])
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("weight artifact lacks valid theta order metadata") from exc
    if stored_order != list(expected_names) or set(tensors) != set(expected_names):
        raise ValueError("weight artifact tensor names or order do not match the parameter index")
    if metadata.get("fs_diloco_theta_sha256") != expected_theta_sha256:
        raise ValueError("weight metadata does not match committed theta identity")
    ordered_tensors: list[torch.Tensor] = []
    published_dtype: torch.dtype | None = None
    for entry in param_index["params"]:
        tensor = tensors[str(entry["name"])]
        if tuple(tensor.shape) != tuple(entry["shape"]):
            raise ValueError(f"weight shape mismatch for {entry['name']}")
        if int(tensor.numel()) != int(entry["numel"]):
            raise ValueError(f"weight size mismatch for {entry['name']}")
        if published_dtype is not None and tensor.dtype != published_dtype:
            raise ValueError("weight artifact contains mixed tensor dtypes")
        published_dtype = tensor.dtype
        ordered_tensors.append(tensor.reshape(-1))
    if not ordered_tensors:
        raise ValueError("weight artifact cannot represent an empty parameter index")
    theta = torch.empty(int(param_index["total_numel"]), dtype=dtype, device=device)
    for entry, tensor in zip(param_index["params"], ordered_tensors, strict=True):
        offset = int(entry["offset"])
        numel = int(entry["numel"])
        theta[offset : offset + numel].copy_(tensor, non_blocking=False)
    return theta


def _protocol_dtype_name(dtype: torch.dtype) -> str:
    """Encode a tensor dtype using the exact proposal vocabulary."""

    mapping = {
        torch.float32: "float32",
        torch.bfloat16: "bfloat16",
    }
    try:
        return mapping[dtype]
    except KeyError as exc:
        raise ValueError(f"unsupported protocol tensor dtype: {dtype}") from exc
