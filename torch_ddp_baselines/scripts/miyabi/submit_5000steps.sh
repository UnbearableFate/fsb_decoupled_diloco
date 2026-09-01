#!/bin/bash

# Submit both baseline modes from one immutable configuration and candidate.

set -eEuo pipefail
trap 'echo "[ERROR] Baseline submission failed at line $LINENO" >&2' ERR

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/../../.." && pwd -P)"
CONTROL_ROOT="${1:-}"
REPORT_ROOT="${2:-}"
CONFIG="${3:-$PROJECT_ROOT/torch_ddp_baselines/configs/gpt2_wikitext2_8n_5000steps.yaml}"
PREPARE_ONLY="${PREPARE_ONLY:-0}"
QUEUE="${BASELINE_QUEUE:-debug-g}"
WALLTIME="${BASELINE_WALLTIME:-00:30:00}"
PBS_SCRIPT="$SCRIPT_DIR/run_gpt2_wikitext2_5000steps.pbs"

case "$PREPARE_ONLY" in
  0|1) ;;
  *)
    echo "PREPARE_ONLY must be 0 or 1." >&2
    exit 2
    ;;
esac
if [[ "$PREPARE_ONLY" == 1 ]]; then
  case "$(hostname)" in
    mg[0-9]*) ;;
    *)
      echo "Run prepare-only validation in a Miyabi compute allocation." >&2
      exit 2
      ;;
  esac
  : "${PBS_JOBID:?Prepare-only validation requires PBS_JOBID}"
else
  case "$(hostname)" in
    miyabi-g*|miyabi-c*) ;;
    *)
      echo "Run formal submission on a Miyabi login host." >&2
      exit 2
      ;;
  esac
  if [[ -n "${PBS_JOBID:-}" ]]; then
    echo "Run formal submission outside a PBS allocation." >&2
    exit 2
  fi
fi

if [[ -z "$CONTROL_ROOT" || -z "$REPORT_ROOT" ]]; then
  echo "Usage: $0 CONTROL_WORKTREE REPORT_ROOT [CONFIG]" >&2
  exit 2
fi
CONTROL_ROOT="$(cd -- "$CONTROL_ROOT" && pwd -P)"
REPORT_ROOT="$(cd -- "$REPORT_ROOT" && pwd -P)"
CONFIG="$(readlink -f -- "$CONFIG")"
if [[ "$CONTROL_ROOT" == "$PROJECT_ROOT" ]]; then
  echo "The candidate and control worktrees must be different." >&2
  exit 2
fi
case "$REPORT_ROOT/" in
  "$CONTROL_ROOT/"*) ;;
  *)
    echo "REPORT_ROOT must be inside the control worktree." >&2
    exit 2
    ;;
esac
case "$CONFIG" in
  "$PROJECT_ROOT"/*) ;;
  *)
    echo "CONFIG must be a candidate-owned file." >&2
    exit 2
    ;;
esac

CANDIDATE_COMMIT="$(git -C "$PROJECT_ROOT" rev-parse HEAD)"
if [[ -n "$(git -C "$PROJECT_ROOT" status --porcelain)" ]] || \
  git -C "$PROJECT_ROOT" symbolic-ref -q HEAD >/dev/null; then
  echo "Formal baselines require a clean detached candidate checkout." >&2
  exit 2
fi
if [[ "$(git -C "$CONTROL_ROOT" rev-parse --show-toplevel)" != "$CONTROL_ROOT" ]]; then
  echo "CONTROL_WORKTREE must be the root of a Git worktree." >&2
  exit 2
fi

PYTHON_BIN="$CONTROL_ROOT/.venv/bin/python"
test -x "$PYTHON_BIN"
test -f "$CONFIG"
test -f "$PBS_SCRIPT"
bash -n "$PBS_SCRIPT" "$SCRIPT_DIR/submit_5000steps.sh"
if ! grep -Fxq '#PBS -W group_list=xg24i002' "$PBS_SCRIPT"; then
  echo "Baseline PBS script lacks the required literal group." >&2
  exit 2
fi

CONFIG_FACTS="$(
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PROJECT_ROOT" "$PYTHON_BIN" -c \
    'import sys; from torch_ddp_baselines.config import load_config; c=load_config(sys.argv[1]); print(c.optimizer.name, c.training.max_steps, c.distributed.periodic_average_interval)' \
    "$CONFIG"
)"
read -r OPTIMIZER MAX_STEPS NOMINAL_LOCAL_STEPS <<<"$CONFIG_FACTS"
if (( MAX_STEPS % NOMINAL_LOCAL_STEPS != 0 )); then
  echo "Baseline config does not define an integral nominal global coordinate." >&2
  exit 2
fi
NOMINAL_GLOBAL_STEPS=$((MAX_STEPS / NOMINAL_LOCAL_STEPS))

STAMP="$(date +%Y%m%d_%H%M%S)"
CANDIDATE_SHORT="${CANDIDATE_COMMIT:0:12}"
DDP_RUN_ID="${STAMP}_torch_ddp_${OPTIMIZER}_gpt2_wikitext2_8n_${MAX_STEPS}"
PAVG_RUN_ID="${STAMP}_torch_periodic_average_${OPTIMIZER}_gpt2_wikitext2_8n_${MAX_STEPS}"
DDP_RUN_ROOT="$CONTROL_ROOT/runs/torch_ddp_baselines/$CANDIDATE_SHORT/$DDP_RUN_ID"
PAVG_RUN_ROOT="$CONTROL_ROOT/runs/torch_ddp_baselines/$CANDIDATE_SHORT/$PAVG_RUN_ID"
DDP_LOG_ROOT="$CONTROL_ROOT/logs/torch_ddp_baselines/$CANDIDATE_SHORT/$DDP_RUN_ID"
PAVG_LOG_ROOT="$CONTROL_ROOT/logs/torch_ddp_baselines/$CANDIDATE_SHORT/$PAVG_RUN_ID"
if [[ "$PREPARE_ONLY" == 1 ]]; then
  MODE=prepare-only
  EVIDENCE_NAMESPACE=preflight
else
  MODE=formal
  EVIDENCE_NAMESPACE=formal
fi
DDP_EVIDENCE="$REPORT_ROOT/$EVIDENCE_NAMESPACE/baselines/$DDP_RUN_ID.json"
PAVG_EVIDENCE="$REPORT_ROOT/$EVIDENCE_NAMESPACE/baselines/$PAVG_RUN_ID.json"
DDP_ALLOCATION_LOG="${DDP_LOG_ROOT}_allocation.log"
PAVG_ALLOCATION_LOG="${PAVG_LOG_ROOT}_allocation.log"
CACHE_ROOT="$CONTROL_ROOT/.cache/torch_ddp_baselines"

for path in \
  "$DDP_RUN_ROOT" "$PAVG_RUN_ROOT" "$DDP_LOG_ROOT" "$PAVG_LOG_ROOT" \
  "$DDP_EVIDENCE" "$PAVG_EVIDENCE"; do
  if [[ -e "$path" ]]; then
    echo "Generated baseline output already exists: $path" >&2
    exit 2
  fi
done
for value in \
  "$PROJECT_ROOT" "$PYTHON_BIN" "$CONFIG" "$CANDIDATE_COMMIT" "$CACHE_ROOT" \
  "$DDP_RUN_ID" "$DDP_RUN_ROOT" "$DDP_LOG_ROOT" "$DDP_EVIDENCE" \
  "$PAVG_RUN_ID" "$PAVG_RUN_ROOT" "$PAVG_LOG_ROOT" "$PAVG_EVIDENCE"; do
  if [[ "$value" == *","* || "$value" == *"="* || \
    "$value" == *$'\n'* || "$value" == *$'\r'* ]]; then
    echo "PBS variable value contains an unsupported character: $value" >&2
    exit 2
  fi
done

if [[ "$PREPARE_ONLY" == 1 ]]; then
  DDP_JOB=NOT_SUBMITTED
  PAVG_JOB=NOT_SUBMITTED
else
  mkdir -p \
    "$(dirname -- "$DDP_ALLOCATION_LOG")" \
    "$(dirname -- "$DDP_EVIDENCE")"
  DDP_JOB="$(
    qsub -N "tv_ddp_${OPTIMIZER}_${MAX_STEPS}" -q "$QUEUE" -l "walltime=$WALLTIME" \
      -o "$DDP_ALLOCATION_LOG" \
      -v "PROJECT_ROOT=$PROJECT_ROOT,PYTHON_BIN=$PYTHON_BIN,CONFIG=$CONFIG,MODE=ddp,RUN_ID=$DDP_RUN_ID,RUN_ROOT=$DDP_RUN_ROOT,LOG_ROOT=$DDP_LOG_ROOT,CACHE_ROOT=$CACHE_ROOT,CANDIDATE_COMMIT=$CANDIDATE_COMMIT,EVIDENCE_OUTPUT=$DDP_EVIDENCE" \
      "$PBS_SCRIPT"
  )"
  if [[ -z "$DDP_JOB" ]]; then
    echo "DDP submission returned no job ID." >&2
    exit 1
  fi
  printf 'submitted_ddp_job=%s\n' "$DDP_JOB"
  PAVG_JOB="$(
    qsub -N "tv_pavg_${OPTIMIZER}_${MAX_STEPS}" -q "$QUEUE" -l "walltime=$WALLTIME" \
      -o "$PAVG_ALLOCATION_LOG" \
      -v "PROJECT_ROOT=$PROJECT_ROOT,PYTHON_BIN=$PYTHON_BIN,CONFIG=$CONFIG,MODE=periodic_average,RUN_ID=$PAVG_RUN_ID,RUN_ROOT=$PAVG_RUN_ROOT,LOG_ROOT=$PAVG_LOG_ROOT,CACHE_ROOT=$CACHE_ROOT,CANDIDATE_COMMIT=$CANDIDATE_COMMIT,EVIDENCE_OUTPUT=$PAVG_EVIDENCE" \
      "$PBS_SCRIPT"
  )"
  if [[ -z "$PAVG_JOB" ]]; then
    echo "Periodic-average submission returned no job ID; DDP job is $DDP_JOB." >&2
    exit 1
  fi
fi

printf '%s\n' \
  "mode=$MODE" \
  "candidate_commit=$CANDIDATE_COMMIT" \
  "config=$CONFIG" \
  "optimizer=$OPTIMIZER" \
  "max_steps=$MAX_STEPS" \
  "nominal_local_steps=$NOMINAL_LOCAL_STEPS" \
  "nominal_global_steps=$NOMINAL_GLOBAL_STEPS" \
  "queue=$QUEUE" \
  "walltime=$WALLTIME" \
  "ddp_job_id=$DDP_JOB" \
  "ddp_run_id=$DDP_RUN_ID" \
  "ddp_run_root=$DDP_RUN_ROOT" \
  "ddp_log_root=$DDP_LOG_ROOT" \
  "ddp_allocation_log=$DDP_ALLOCATION_LOG" \
  "ddp_evidence_output=$DDP_EVIDENCE" \
  "periodic_job_id=$PAVG_JOB" \
  "periodic_run_id=$PAVG_RUN_ID" \
  "periodic_run_root=$PAVG_RUN_ROOT" \
  "periodic_log_root=$PAVG_LOG_ROOT" \
  "periodic_allocation_log=$PAVG_ALLOCATION_LOG" \
  "periodic_evidence_output=$PAVG_EVIDENCE"
