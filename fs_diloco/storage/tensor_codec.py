"""Digest-free safetensors codecs for current protocol artifacts."""

from __future__ import annotations

import stat
from pathlib import Path, PurePosixPath
from typing import Any

import torch
from safetensors import safe_open
from safetensors.torch import save

from ..core.config import OuterOptimizerSection
from ..modeling.outer_optim import state_from_tensors, state_to_tensors, validate_outer_state
from ..modeling.param_index import flat_to_named_tensors, load_flat_into_model
from .atomic_io import CreateOnlyPublication, publish_create_only_bytes


def dtype_from_name(name: str) -> torch.dtype:
    """Decode the exact floating-point dtype names allowed by the protocol."""

    mapping = {"float32": torch.float32, "bfloat16": torch.bfloat16}
    if name not in mapping:
        raise ValueError(f"unsupported tensor dtype: {name}")
    return mapping[name]


def encode_global_weights(
    theta: torch.Tensor,
    param_index: dict[str, Any],
    *,
    dtype: torch.dtype | None = None,
) -> bytes:
    """Serialize deterministic named weights in the in-memory index order."""

    if theta.ndim != 1 or int(theta.numel()) != int(param_index["total_numel"]):
        raise ValueError("global weights must match the flat parameter index")
    if theta.dtype not in {torch.float32, torch.bfloat16}:
        raise ValueError("global weights dtype is not supported")
    if not bool(torch.isfinite(theta).all().item()):
        raise ValueError("global weights contain non-finite values")
    published = theta.detach().cpu().contiguous()
    if dtype is not None:
        published = published.to(dtype=dtype)
    return save(flat_to_named_tensors(published, param_index))


def encode_outer_state(
    state: dict[str, torch.Tensor],
    config: OuterOptimizerSection,
    *,
    expected_numel: int,
    expected_version: int,
    dtype: torch.dtype | None = None,
) -> bytes:
    """Validate and serialize the exact optimizer state for one global version."""

    validate_outer_state(
        state,
        config,
        expected_numel=expected_numel,
        expected_version=expected_version,
    )
    return save(state_to_tensors(state, dtype=dtype))


def publish_local_update(
    path: str | Path,
    local_params: torch.Tensor,
    param_index: dict[str, Any],
    *,
    dtype: torch.dtype | None = None,
) -> CreateOnlyPublication:
    """Publish one finite flat local-parameter snapshot at a fresh UUID path."""

    flat = local_params.detach().cpu().contiguous()
    if dtype is not None:
        flat = flat.to(dtype=dtype)
    if int(flat.numel()) != int(param_index["total_numel"]):
        raise ValueError("local update size does not match the parameter index")
    if not bool(torch.isfinite(flat).all().item()):
        raise ValueError("local update contains non-finite values")
    payload = save({"local_params": flat})

    def validate_temporary(temporary: Path) -> None:
        """Reopen the fsynced temporary file before its create-only link."""

        _validated_update_tensor(temporary, param_index, device="cpu", dtype=flat.dtype)

    return publish_create_only_bytes(
        path,
        payload,
        validate_temporary=validate_temporary,
    )


def load_update_vector(
    run_root: str | Path,
    relative_path: str,
    param_index: dict[str, Any],
    *,
    device: str | torch.device = "cpu",
    dtype: torch.dtype = torch.float32,
) -> torch.Tensor:
    """Load one SQLite-referenced finite local-parameter snapshot."""

    path = _resolve_artifact(run_root, relative_path)
    return _validated_update_tensor(path, param_index, device=device, dtype=dtype)


def load_global_weights_flat(
    run_root: str | Path,
    relative_path: str,
    param_index: dict[str, Any],
    *,
    device: str | torch.device = "cpu",
    dtype: torch.dtype = torch.float32,
) -> torch.Tensor:
    """Load one committed global using only its path and in-memory index."""

    tensors = _load_tensors(_resolve_artifact(run_root, relative_path))
    return _validated_global_theta(tensors, param_index, device=device, dtype=dtype)


@torch.no_grad()
def load_global_weights_into_model(
    run_root: str | Path,
    relative_path: str,
    model: torch.nn.Module,
    param_index: dict[str, Any],
) -> None:
    """Validate and replace model parameters from one committed global path."""

    reference = next(model.parameters(), None)
    if reference is None:
        raise ValueError("global weights cannot be loaded into a parameterless model")
    theta = load_global_weights_flat(
        run_root,
        relative_path,
        param_index,
        device=reference.device,
        dtype=reference.dtype,
    )
    load_flat_into_model(model, theta, param_index)


def load_outer_state(
    run_root: str | Path,
    relative_path: str,
    config: OuterOptimizerSection,
    expected_numel: int,
    expected_version: int,
    *,
    device: str | torch.device = "cpu",
    dtype: torch.dtype | None = None,
) -> dict[str, torch.Tensor]:
    """Load the optimizer sidecar deterministically derived from a global path."""

    tensors = _load_tensors(_resolve_artifact(run_root, relative_path))
    return state_from_tensors(
        tensors,
        config,
        expected_numel=expected_numel,
        expected_version=expected_version,
        device=device,
        dtype=dtype,
    )


def _resolve_artifact(run_root: str | Path, relative_path: str) -> Path:
    """Resolve one canonical immutable regular file beneath the run root."""

    relative = PurePosixPath(relative_path)
    if (
        relative.is_absolute()
        or "\\" in relative_path
        or relative.as_posix() != relative_path
        or any(part in {"", ".", ".."} for part in relative.parts)
    ):
        raise ValueError("artifact path must be canonical and run-relative")
    root = Path(run_root).resolve()
    path = root.joinpath(*relative.parts)
    if not path.exists():
        raise FileNotFoundError(path)
    if path.is_symlink() or not path.is_file() or path.resolve() != path:
        raise ValueError("artifact must be a real file inside the run root")
    metadata = path.stat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o222:
        raise ValueError("artifact must be an immutable regular file")
    return path


def _load_tensors(path: Path) -> dict[str, torch.Tensor]:
    """Materialize every tensor while closing the safetensors mapping promptly."""

    with safe_open(str(path), framework="pt", device="cpu") as handle:
        return {name: handle.get_tensor(name) for name in handle.keys()}


def _validated_update_tensor(
    path: Path,
    param_index: dict[str, Any],
    *,
    device: str | torch.device,
    dtype: torch.dtype,
) -> torch.Tensor:
    """Load one exact finite ``local_params`` vector."""

    tensors = _load_tensors(path)
    if set(tensors) != {"local_params"}:
        raise ValueError("update artifact must contain only local_params")
    tensor = tensors["local_params"]
    if tensor.ndim != 1 or int(tensor.numel()) != int(param_index["total_numel"]):
        raise ValueError("update tensor size does not match the parameter index")
    if tensor.dtype not in {torch.float32, torch.bfloat16}:
        raise ValueError("update tensor dtype is not supported")
    if not bool(torch.isfinite(tensor).all().item()):
        raise ValueError("update tensor contains non-finite values")
    return tensor.detach().to(device=device, dtype=dtype)


def _validated_global_theta(
    tensors: dict[str, torch.Tensor],
    param_index: dict[str, Any],
    *,
    device: str | torch.device,
    dtype: torch.dtype,
) -> torch.Tensor:
    """Copy schema-valid named weights into one flat destination tensor."""

    expected_names = tuple(str(entry["name"]) for entry in param_index["params"])
    if set(tensors) != set(expected_names):
        raise ValueError("weight artifact tensor names do not match the parameter index")
    theta = torch.empty(int(param_index["total_numel"]), dtype=dtype, device=device)
    published_dtype: torch.dtype | None = None
    for entry in param_index["params"]:
        tensor = tensors[str(entry["name"])]
        if tuple(tensor.shape) != tuple(entry["shape"]):
            raise ValueError(f"weight shape mismatch for {entry['name']}")
        if tensor.dtype not in {torch.float32, torch.bfloat16}:
            raise ValueError("weight artifact dtype is not supported")
        if published_dtype is not None and tensor.dtype != published_dtype:
            raise ValueError("weight artifact contains mixed tensor dtypes")
        if not bool(torch.isfinite(tensor).all().item()):
            raise ValueError("weight artifact contains non-finite values")
        published_dtype = tensor.dtype
        offset = int(entry["offset"])
        numel = int(entry["numel"])
        theta[offset : offset + numel].copy_(tensor.reshape(-1), non_blocking=False)
    if published_dtype is None:
        raise ValueError("weight artifact cannot represent an empty parameter index")
    return theta
