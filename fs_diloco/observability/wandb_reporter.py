"""Provide lazily loaded, best-effort W&B reporting for active Syncer debug."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.config import config_to_dict
from ..storage.run_initializer import RuntimeRun


class WandbReporter:
    """Own one optional W&B run without modifying local evidence or authority."""

    def __init__(self, run: Any, *, logger: logging.Logger) -> None:
        """Retain one successfully initialized SDK run and its warning sink."""

        self._run = run  # SDK run owned until the first close.
        self._logger = logger  # Active Syncer stdout logger.
        self._closed = False  # Idempotent finish guard.

    @classmethod
    def try_open(
        cls,
        *,
        runtime_run: RuntimeRun,
        created_at: float,
        logger: logging.Logger,
        wandb_init: Callable[..., Any] | None = None,
    ) -> "WandbReporter | None":
        """Initialize once, reject directory escape, and never downgrade transport mode."""

        try:
            if wandb_init is None:
                import wandb

                wandb_init = wandb.init
            config = runtime_run.config
            project, name = wandb_identity(config, created_at)
            kwargs: dict[str, Any] = {
                "mode": config.wandb.mode,
                "dir": str(runtime_run.paths.shared_root),
                "project": project,
                "name": name,
                "id": config.run.run_id,
                "resume": "allow",
                "entity": config.wandb.entity,
                "tags": config.wandb.tags,
                "config": config_to_dict(config),
            }
            if config.wandb.mode == "online":
                kwargs["force"] = True
            run = wandb_init(**kwargs)
            try:
                effective = Path(run.dir).resolve()
                allowed = (runtime_run.paths.shared_root / "wandb").resolve()
                if not effective.is_relative_to(allowed):
                    raise RuntimeError("W&B effective directory escaped run-root/wandb")
                run.define_metric("global/step")
                for namespace in ("train", "learner_debug", "syncer", "merge", "validation"):
                    run.define_metric(f"{namespace}/*", step_metric="global/step")
            except Exception:
                try:
                    run.finish()
                except Exception:
                    pass
                raise
            return cls(run, logger=logger)
        except Exception as exc:
            logger.warning(
                "W&B stage=init failed error_category=%s", type(exc).__name__
            )
            return None

    def log_cycle(self, row: Mapping[str, object]) -> None:
        """Best-effort append the exact locally successful cycle mapping."""

        try:
            self._run.log(dict(row))
        except Exception as exc:
            self._logger.warning(
                "W&B stage=history failed error_category=%s", type(exc).__name__
            )

    def update_terminal(self, row: Mapping[str, object]) -> None:
        """Best-effort update summary with the exact locally successful terminal mapping."""

        try:
            self._run.summary.update(dict(row))
        except Exception as exc:
            self._logger.warning(
                "W&B stage=summary failed error_category=%s", type(exc).__name__
            )

    def close(self) -> None:
        """Best-effort finish the owned SDK run at most once."""

        if self._closed:
            return
        self._closed = True
        try:
            self._run.finish()
        except Exception as exc:
            self._logger.warning(
                "W&B stage=finish failed error_category=%s", type(exc).__name__
            )


def wandb_identity(config: Any, created_at: float) -> tuple[str, str]:
    """Derive stable project and run names from immutable resolved inputs."""

    created = datetime.fromtimestamp(created_at, tz=timezone.utc)
    dataset = _slug(config.data.dataset_name)
    if config.data.dataset_config_name is not None:
        dataset = f"{dataset}-{_slug(config.data.dataset_config_name)}"
    project = f"fsd-{_slug(config.model.name_or_path)}-{dataset}-{created:%Y%m}"
    name = "-".join(
        (
            _slug(config.run.name),
            _slug(config.inner_optimizer.name),
            _slug(config.run.run_id),
            created.strftime("%y%m%d%H%M"),
        )
    )
    return project, name


def _slug(value: str) -> str:
    """Normalize one W&B identity component to a nonempty ASCII slug."""

    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    if not slug:
        raise ValueError("W&B identity component normalizes to an empty slug")
    return slug
