"""Behavioral tests for explicit run preparation and lm-eval result publication."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch
import yaml

from fs_diloco.tools import evaluation


class ExportModel(torch.nn.Module):
    """Provide one parameter and the Hugging Face save interface used by export."""

    def __init__(self) -> None:
        """Create the sole exported parameter."""

        super().__init__()
        self.weight = torch.nn.Parameter(torch.tensor([1.0]))  # Exported model state.

    def save_pretrained(self, output: Path, *, safe_serialization: bool) -> None:
        """Write one recognizable model artifact to the claimed output directory."""

        assert safe_serialization
        (output / "model.safetensors").write_bytes(b"model")


class ExportTokenizer:
    """Provide the tokenizer save interface used by FS checkpoint export."""

    def save_pretrained(self, output: Path) -> None:
        """Write one recognizable tokenizer artifact."""

        (output / "tokenizer.json").write_text("{}\n", encoding="utf-8")


class CompiledExportModel(torch.nn.Module):
    """Mimic the compiled wrapper whose indexed names include ``_orig_mod``."""

    def __init__(self) -> None:
        """Retain the raw model under the same attribute used by torch.compile."""

        super().__init__()
        self._orig_mod = ExportModel()  # Raw Hugging Face model saved after indexed loading.


def _training_run(checkpoint: Path) -> evaluation.TrainingRun:
    """Build one complete prepared-run record for runner and CSV tests."""

    return evaluation.TrainingRun(
        training_system="ddp",
        optimizer="adamw",
        run_id="run-1",
        source_run_path=str(checkpoint.parent),
        model_id="gpt2",
        model_revision="a" * 40,
        tokenizer_revision="b" * 40,
        dataset_id="Salesforce/wikitext",
        dataset_subset="wikitext-2-raw-v1",
        dataset_revision="c" * 40,
        training_seed=1337,
        training_created_at="2026-09-01T00:00:00Z",
        checkpoint_path=str(checkpoint),
    )


def _eval_config(path: Path) -> None:
    """Write the complete supported official YAML surface for one task."""

    path.write_text(
        yaml.safe_dump(
            {
                "model": "hf",
                "model_args": {"pretrained": None, "dtype": "bfloat16"},
                "tasks": ["piqa"],
                "num_fewshot": 0,
                "batch_size": 8,
                "device": "cuda:0",
                "seed": [0, 1234, 1234, 1234],
                "output_path": None,
                "use_cache": None,
                "cache_requests": {
                    "cache_requests": True,
                    "rewrite_requests_cache": False,
                    "delete_requests_cache": False,
                },
                "log_samples": True,
                "include_path": None,
                "apply_chat_template": False,
                "gen_kwargs": {},
                "metadata": {
                    "eval_suite": "gpt2-causal-0shot",
                    "eval_config_id": "gpt2-causal-0shot-v1",
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )


def _raw_result() -> dict[str, object]:
    """Return one realistic harness result with metric and sample evidence."""

    return {
        "results": {"piqa": {"acc,none": 0.5, "acc_stderr,none": 0.01}},
        "configs": {"piqa": {"metric_list": [{"metric": "acc"}]}},
        "versions": {"piqa": 1},
        "n-shot": {"piqa": 0},
        "higher_is_better": {"piqa": {"acc": True}},
        "n-samples": {"piqa": {"original": 100, "effective": 100}},
    }


def _write_eval_package(package: Path, run: evaluation.TrainingRun) -> None:
    """Create one completed evaluation package consumed by CSV publication."""

    raw = package / "raw" / "results.json"
    raw.parent.mkdir(parents=True)
    raw.write_text(json.dumps(_raw_result()), encoding="utf-8")
    config = package / "resolved.yaml"
    _eval_config(config)
    (package / "evaluation.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "status": "PASS",
                "eval_created_at": "2026-09-01T01:00:00Z",
                "training_system": run.training_system,
                "run_id": run.run_id,
                "checkpoint_path": run.checkpoint_path,
                "harness_version": evaluation.HARNESS_VERSION,
                "resolved_config_path": "resolved.yaml",
                "raw_result_path": "raw/results.json",
                "sample_log_paths": ["raw/piqa_samples.jsonl"],
            }
        ),
        encoding="utf-8",
    )


def test_fs_export_reads_only_the_selected_current_global(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FS export must leave its source untouched and record the selected global."""

    source = tmp_path / "source"
    source.mkdir()
    marker = source / "marker"
    marker.write_bytes(b"unchanged")
    model_config = SimpleNamespace(name_or_path="gpt2", compile=True)
    runtime = SimpleNamespace(
        paths=SimpleNamespace(shared_root=source),
        config=SimpleNamespace(model=model_config),
        run_record={"run_id": "fs-run"},
    )
    global_model = SimpleNamespace(version=25, weight_relative_path="globals/current.safetensors")
    observed: dict[str, object] = {}

    def load_weights(
        run_root: Path,
        relative_path: str,
        model: torch.nn.Module,
        param_index: dict[str, object],
    ) -> None:
        """Record the production loader inputs selected by the exporter."""

        observed.update(
            run_root=run_root,
            relative_path=relative_path,
            model=model,
            param_index=param_index,
        )

    monkeypatch.setattr(evaluation, "load_causal_lm", lambda _config: CompiledExportModel())
    monkeypatch.setattr(evaluation, "load_tokenizer", lambda _config: ExportTokenizer())
    monkeypatch.setattr(evaluation, "build_param_index", lambda *_args, **_kwargs: {"params": []})
    monkeypatch.setattr(evaluation, "load_global_weights_into_model", load_weights)

    output = evaluation.export_fs_checkpoint(runtime, global_model, tmp_path / "export")

    assert marker.read_bytes() == b"unchanged"
    assert observed["run_root"] == source.resolve()
    assert observed["relative_path"] == global_model.weight_relative_path
    assert isinstance(observed["model"], CompiledExportModel)
    assert (output / "model.safetensors").is_file()
    provenance = json.loads((output / "fs_diloco_export.json").read_text(encoding="utf-8"))
    assert provenance["global_version"] == 25


def test_runner_resolves_yaml_and_records_cli_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Official YAML resolution must bind the checkpoint and retain every CLI override."""

    checkpoint = tmp_path / "checkpoint"
    checkpoint.mkdir()
    run = _training_run(checkpoint.resolve())
    prepared = tmp_path / "prepared.json"
    prepared.write_text(
        json.dumps({"schema_version": 1, "runs": [evaluation.asdict(run)]}),
        encoding="utf-8",
    )
    config = tmp_path / "eval.yaml"
    _eval_config(config)
    monkeypatch.setattr(evaluation, "_harness_version", lambda: evaluation.HARNESS_VERSION)

    def run_harness(command: list[str], **_kwargs: object) -> SimpleNamespace:
        """Materialize the official raw files expected from one successful invocation."""

        resolved = yaml.safe_load(Path(command[-1]).read_text(encoding="utf-8"))
        raw = Path(resolved["output_path"])
        raw.mkdir(parents=True)
        (raw / "results.json").write_text(json.dumps(_raw_result()), encoding="utf-8")
        (raw / "piqa_samples.jsonl").write_text("{}\n", encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(evaluation.subprocess, "run", run_harness)

    preflight_package = tmp_path / "preflight"
    preflight = evaluation.run_evaluation(
        prepared,
        "ddp",
        "run-1",
        config,
        preflight_package,
        ["batch_size=4"],
        prepare_only=True,
    )
    assert preflight["status"] == "PREPARED"
    assert not (preflight_package / "stdout.log").exists()

    result = evaluation.run_evaluation(
        prepared,
        "ddp",
        "run-1",
        config,
        tmp_path / "package",
        ["batch_size=4"],
    )

    record = json.loads((tmp_path / "package" / "resolved-record.json").read_text(encoding="utf-8"))
    assert result["status"] == "PASS"
    assert record["cli_overrides"] == {"batch_size": 4}
    assert record["resolved_config"]["model_args"]["pretrained"] == str(checkpoint.resolve())
    assert record["resolved_config"]["cache_requests"]["cache_requests"] is True
    assert "limit" not in record["resolved_config"]

    invalid = yaml.safe_load(config.read_text(encoding="utf-8"))
    invalid["cache_requests"] = True
    invalid_config = tmp_path / "invalid.yaml"
    invalid_config.write_text(yaml.safe_dump(invalid), encoding="utf-8")
    with pytest.raises(ValueError, match="official YAML mapping"):
        evaluation.run_evaluation(
            prepared,
            "ddp",
            "run-1",
            invalid_config,
            tmp_path / "invalid-package",
            prepare_only=True,
        )


def test_runner_records_invalid_success_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A zero harness exit without required raw evidence remains a recorded failure."""

    checkpoint = tmp_path / "checkpoint"
    checkpoint.mkdir()
    run = _training_run(checkpoint.resolve())
    prepared = tmp_path / "prepared.json"
    prepared.write_text(
        json.dumps({"schema_version": 1, "runs": [evaluation.asdict(run)]}),
        encoding="utf-8",
    )
    config = tmp_path / "eval.yaml"
    _eval_config(config)
    monkeypatch.setattr(evaluation, "_harness_version", lambda: evaluation.HARNESS_VERSION)
    monkeypatch.setattr(
        evaluation.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0),
    )

    package = tmp_path / "package"
    with pytest.raises(RuntimeError, match="produced 0 result"):
        evaluation.run_evaluation(prepared, "ddp", "run-1", config, package)

    failure = json.loads((package / "evaluation-failure.json").read_text(encoding="utf-8"))
    assert failure["exit_status"] == 0
    assert failure["error_category"] == "RuntimeError"


def test_csv_deduplicates_equal_rows_and_rejects_conflicts() -> None:
    """One stable identity may collapse only when every published value agrees."""

    row = {field: field for field in evaluation.CSV_FIELDS}
    assert evaluation._deduplicate_rows([row, row.copy()]) == [row]
    conflict = row.copy()
    conflict["value"] = "different"
    with pytest.raises(ValueError, match="conflicting duplicate"):
        evaluation._deduplicate_rows([row, conflict])


def test_csv_publication_is_package_relative_and_create_only(tmp_path: Path) -> None:
    """CSV rows keep raw locators, omit unavailable stderr, and never replace output."""

    checkpoint = tmp_path / "checkpoint"
    checkpoint.mkdir()
    run = _training_run(checkpoint.resolve())
    package_root = tmp_path / "report"
    eval_package = package_root / "evaluations" / "run-1"
    _write_eval_package(eval_package, run)
    raw_path = eval_package / "raw" / "results.json"
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    raw["results"]["piqa"]["acc_stderr,none"] = "N/A"
    raw_path.write_text(json.dumps(raw), encoding="utf-8")
    prepared = package_root / "prepared.json"
    prepared.write_text(
        json.dumps({"schema_version": 1, "runs": [evaluation.asdict(run)]}),
        encoding="utf-8",
    )
    listed = package_root / "evaluations.json"
    listed.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "evaluations": [
                    {
                        "training_system": "ddp",
                        "run_id": "run-1",
                        "package_path": "evaluations/run-1",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    output = package_root / "results.csv"

    result = evaluation.summarize_evaluations(prepared, listed, package_root, output)

    with output.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert result["row_count"] == 1
    assert rows[0]["raw_result_path"] == "evaluations/run-1/raw/results.json"
    assert rows[0]["metric_stderr"] == ""
    with pytest.raises(FileExistsError):
        evaluation.summarize_evaluations(prepared, listed, package_root, output)
