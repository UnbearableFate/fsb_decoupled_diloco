#!/bin/bash

# Submit one Experiment 05 scenario and explicit config profile from an immutable candidate.

set -eEuo pipefail
trap 'echo "[ERROR] Experiment 05 submission failed at line $LINENO" >&2' ERR

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/../../.." && pwd -P)"
if [[ $# -ne 4 ]]; then
  echo "Usage: $0 SCENARIO CONFIG_PROFILE CONTROL_WORKTREE REPORT_ROOT" >&2
  exit 2
fi
SCENARIO="$1"
CONFIG_PROFILE="$2"
CONTROL_ROOT="$3"
REPORT_ROOT="$4"
PREPARE_ONLY="${PREPARE_ONLY:-0}"

case "$SCENARIO" in
  normal) EXPERIMENT_ID=1 ;;
  stagger_4_4) EXPERIMENT_ID=2 ;;
  stagger_3_3_2) EXPERIMENT_ID=3 ;;
  learner_failure_simultaneous) EXPERIMENT_ID=4 ;;
  learner_failure_staggered) EXPERIMENT_ID=5 ;;
  syncer_failureous) EXPERIMENT_ID=6 ;;
  dual_syncer) EXPERIMENT_ID=7 ;;
  *)
    echo "Unsupported scenario: $SCENARIO" >&2
    exit 2
    ;;
esac

case "$CONFIG_PROFILE" in
  adamw)
    OPTIMIZER=adamw
    CONFIG="$SCRIPT_DIR/experiment_adamw.yaml"
    ;;
  muon)
    OPTIMIZER=muon
    CONFIG="$SCRIPT_DIR/experiment_muon.yaml"
    ;;
  muon-short)
    OPTIMIZER=muon
    CONFIG="$SCRIPT_DIR/experiment_muon_short.yaml"
    ;;
  *)
    echo "CONFIG_PROFILE must be adamw, muon, or muon-short." >&2
    exit 2
    ;;
esac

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
  if [[ -z "${PBS_JOBID:-}" ]]; then
    echo "Prepare-only validation requires PBS_JOBID." >&2
    exit 2
  fi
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
if [[ -z "$CONTROL_ROOT" ]]; then
  echo "A separate control worktree is required." >&2
  exit 2
fi
if [[ -z "$REPORT_ROOT" || ! -d "$REPORT_ROOT" ]]; then
  echo "An existing active report root is required." >&2
  exit 2
fi
CONTROL_ROOT="$(cd -- "$CONTROL_ROOT" && pwd -P)"
REPORT_ROOT="$(cd -- "$REPORT_ROOT" && pwd -P)"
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

CANDIDATE_COMMIT="$(git -C "$PROJECT_ROOT" rev-parse HEAD)"
if [[ -n "$(git -C "$PROJECT_ROOT" status --porcelain)" ]]; then
  echo "The candidate checkout must be clean." >&2
  exit 2
fi
if git -C "$PROJECT_ROOT" symbolic-ref -q HEAD >/dev/null; then
  echo "Formal runs require a detached candidate checkout." >&2
  exit 2
fi
if [[ "$(git -C "$CONTROL_ROOT" rev-parse --show-toplevel)" != "$CONTROL_ROOT" ]]; then
  echo "CONTROL_WORKTREE must be the root of a Git worktree." >&2
  exit 2
fi

ACTOR_PYTHON_BIN="$CONTROL_ROOT/.venv/bin/python"
CONFIG="$(readlink -f -- "$CONFIG")"
PBS_SCRIPT="$SCRIPT_DIR/run_experiment.pbs"
QUEUE=debug-g
WALLTIME=00:25:00
TIMEOUT_SECONDS=1380
CANDIDATE_SHORT="${CANDIDATE_COMMIT:0:12}"
CACHE_ROOT="$CONTROL_ROOT/.cache/fs_diloco"

test -x "$ACTOR_PYTHON_BIN"
test -f "$CONFIG"
test -f "$PBS_SCRIPT"
CONFIG_OPTIMIZER="$(
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PROJECT_ROOT" "$ACTOR_PYTHON_BIN" -c \
    'import sys; from fs_diloco.core.config import load_config; print(load_config(sys.argv[1]).inner_optimizer.name)' \
    "$CONFIG"
)"
if [[ "$CONFIG_OPTIMIZER" != "$OPTIMIZER" ]]; then
  echo "Config profile optimizer does not match its configuration." >&2
  exit 2
fi
case "$CONFIG" in
  "$PROJECT_ROOT"/*) ;;
  *)
    echo "Experiment config must be owned by the candidate checkout." >&2
    exit 2
    ;;
esac
bash -n "$PROJECT_ROOT"/scripts/miyabi/agent/*.pbs
bash -n "$PBS_SCRIPT" "$SCRIPT_DIR/submit.sh"
if ! grep -Fxq '#PBS -W group_list=xg24i002' "$PBS_SCRIPT"; then
  echo "Experiment PBS script lacks the required literal group." >&2
  exit 2
fi

STAMP="$(date +%Y%m%d_%H%M%S)"
RUN_ID="experiment05_e${EXPERIMENT_ID}_${CONFIG_PROFILE}_${SCENARIO}_${STAMP}"
RUN_ROOT="$CONTROL_ROOT/runs/full_protocol/experiment05/$CANDIDATE_SHORT/$RUN_ID"
LOG_ROOT="$CONTROL_ROOT/logs/experiment05/$CANDIDATE_SHORT/$RUN_ID"
ALLOCATION_LOG="$CONTROL_ROOT/logs/experiment05/$CANDIDATE_SHORT/${RUN_ID}_allocation.log"
if [[ "$PREPARE_ONLY" == 1 ]]; then
  MODE=prepare-only
  EVIDENCE_NAMESPACE=preflight
else
  MODE=formal
  EVIDENCE_NAMESPACE=formal
fi
EVIDENCE_OUTPUT="$REPORT_ROOT/$EVIDENCE_NAMESPACE/${STAMP}_e${EXPERIMENT_ID}_${CONFIG_PROFILE}_${SCENARIO}.json"
for value in \
  "$PROJECT_ROOT" "$ACTOR_PYTHON_BIN" "$CONFIG" "$SCENARIO" "$RUN_ID" \
  "$RUN_ROOT" "$LOG_ROOT" "$EVIDENCE_OUTPUT" "$CANDIDATE_COMMIT" "$CACHE_ROOT"; do
  if [[ "$value" == *","* || "$value" == *"="* || "$value" == *$'\n'* || "$value" == *$'\r'* ]]; then
    echo "PBS variable value contains an unsupported character: $value" >&2
    exit 2
  fi
done
if [[ -e "$RUN_ROOT" || -e "$LOG_ROOT" || -e "$EVIDENCE_OUTPUT" ]]; then
  echo "Generated run, log, or evidence path already exists." >&2
  exit 2
fi
mkdir -p \
  "$(dirname -- "$ALLOCATION_LOG")" \
  "$(dirname -- "$EVIDENCE_OUTPUT")"

PBS_VARIABLES="PROJECT_ROOT=$PROJECT_ROOT,PYTHON_BIN=$ACTOR_PYTHON_BIN,CONFIG=$CONFIG,SCENARIO=$SCENARIO,RUN_ID=$RUN_ID,RUN_ROOT=$RUN_ROOT,LOG_ROOT=$LOG_ROOT,EVIDENCE_OUTPUT=$EVIDENCE_OUTPUT,CANDIDATE_COMMIT=$CANDIDATE_COMMIT,FS_DILOCO_CACHE_ROOT=$CACHE_ROOT,TIMEOUT_SECONDS=$TIMEOUT_SECONDS"
if [[ "$PREPARE_ONLY" == 1 ]]; then
  ALLOCATION_JOB_ID=NOT_SUBMITTED
else
  ALLOCATION_JOB_ID="$(
    qsub -q "$QUEUE" -l "walltime=$WALLTIME" -o "$ALLOCATION_LOG" -v "$PBS_VARIABLES" "$PBS_SCRIPT"
  )"
  if [[ -z "$ALLOCATION_JOB_ID" ]]; then
    echo "Submission returned no allocation job ID." >&2
    exit 1
  fi
fi

printf '%s\n' \
  "mode=$MODE" \
  "allocation_job_id=$ALLOCATION_JOB_ID" \
  "experiment_id=$EXPERIMENT_ID" \
  "scenario=$SCENARIO" \
  "config_profile=$CONFIG_PROFILE" \
  "optimizer=$OPTIMIZER" \
  "queue=$QUEUE" \
  "walltime=$WALLTIME" \
  "candidate_commit=$CANDIDATE_COMMIT" \
  "config=$CONFIG" \
  "run_id=$RUN_ID" \
  "run_root=$RUN_ROOT" \
  "log_root=$LOG_ROOT" \
  "evidence_output=$EVIDENCE_OUTPUT" \
  "allocation_log=$ALLOCATION_LOG"
