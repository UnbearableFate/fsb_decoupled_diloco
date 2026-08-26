#!/bin/bash

# Submit exactly one Experiment 05 scenario from a Miyabi login host.

set -eEuo pipefail
trap 'echo "[ERROR] Experiment 05 submission failed at line $LINENO" >&2' ERR

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/../../.." && pwd -P)"
SCENARIO="${1:-}"

case "$SCENARIO" in
  normal) EXPERIMENT_ID=1 ;;
  stagger_4_4) EXPERIMENT_ID=2 ;;
  stagger_3_3_2) EXPERIMENT_ID=3 ;;
  learner_failure_simultaneous) EXPERIMENT_ID=4 ;;
  learner_failure_staggered) EXPERIMENT_ID=5 ;;
  syncer_failureous) EXPERIMENT_ID=6 ;;
  dual_syncer) EXPERIMENT_ID=7 ;;
  *)
    echo "Usage: $0 SCENARIO" >&2
    echo "SCENARIO: normal, stagger_4_4, stagger_3_3_2," >&2
    echo "          learner_failure_simultaneous, learner_failure_staggered," >&2
    echo "          syncer_failureous, dual_syncer" >&2
    exit 2
    ;;
esac

case "$(hostname)" in
  miyabi-g*|miyabi-c*) ;;
  *)
    echo "Run this script on a Miyabi login host (miyabi-g* or miyabi-c*)." >&2
    exit 2
    ;;
esac
if [[ -n "${PBS_JOBID:-}" ]]; then
  echo "Run this command outside a PBS allocation." >&2
  exit 2
fi

PYTHON_BIN="${PYTHON_BIN:-$PROJECT_ROOT/.venv/bin/python}"
ACTOR_PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
CONFIG="$SCRIPT_DIR/experiment.yaml"
PBS_SCRIPT="$SCRIPT_DIR/run_experiment.pbs"
QUEUE=regular-g
WALLTIME=00:25:00
TIMEOUT_SECONDS=1380

test -x "$PYTHON_BIN"
test -x "$ACTOR_PYTHON_BIN"
test -f "$CONFIG"
test -f "$PBS_SCRIPT"
GLOBAL_DATA_CACHE_ROOT="$PROJECT_ROOT/.cache/fs_diloco/data/spec03"
if [[ ! -d "$GLOBAL_DATA_CACHE_ROOT/preprocessed_blocks" ]] || \
  ! find "$GLOBAL_DATA_CACHE_ROOT/preprocessed_blocks" -type f -name manifest.json -print -quit | \
    grep -q .; then
  echo "Experiment 05 warm run requires the completed Experiment 04 global cache." >&2
  exit 2
fi
show_quota

STAMP="$(date +%Y%m%d_%H%M%S)"
RUN_ID="experiment05_e${EXPERIMENT_ID}_${SCENARIO}_${STAMP}"
RUN_ROOT="$PROJECT_ROOT/runs/full_protocol/$RUN_ID"
LOG_ROOT="$PROJECT_ROOT/logs/experiment05/$RUN_ID"
ALLOCATION_LOG="$PROJECT_ROOT/logs/experiment05/${RUN_ID}_allocation.log"
EVIDENCE_OUTPUT="$PROJECT_ROOT/reports/DOING/spec03/artifacts/${STAMP}_e${EXPERIMENT_ID}_${SCENARIO}.json"
for value in \
  "$PROJECT_ROOT" "$PYTHON_BIN" "$ACTOR_PYTHON_BIN" "$CONFIG" "$SCENARIO" \
  "$RUN_ID" "$GLOBAL_DATA_CACHE_ROOT" "$RUN_ROOT" "$LOG_ROOT" "$EVIDENCE_OUTPUT"; do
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
  "$PROJECT_ROOT/logs/experiment05" \
  "$PROJECT_ROOT/reports/DOING/spec03/artifacts"
"$PYTHON_BIN" "$SCRIPT_DIR/validate.py"

PBS_VARIABLES="PROJECT_ROOT=$PROJECT_ROOT,PYTHON_BIN=$ACTOR_PYTHON_BIN,CONFIG=$CONFIG,SCENARIO=$SCENARIO,RUN_ID=$RUN_ID,RUN_ROOT=$RUN_ROOT,LOG_ROOT=$LOG_ROOT,EVIDENCE_OUTPUT=$EVIDENCE_OUTPUT,TIMEOUT_SECONDS=$TIMEOUT_SECONDS"
ALLOCATION_JOB_ID="$(
  qsub -q "$QUEUE" -l "walltime=$WALLTIME" -o "$ALLOCATION_LOG" -v "$PBS_VARIABLES" "$PBS_SCRIPT"
)"
if [[ -z "$ALLOCATION_JOB_ID" ]]; then
  echo "Submission returned no allocation job ID." >&2
  exit 1
fi

printf '%s\n' \
  "allocation_job_id=$ALLOCATION_JOB_ID" \
  "experiment_id=$EXPERIMENT_ID" \
  "scenario=$SCENARIO" \
  "run_id=$RUN_ID" \
  "run_root=$RUN_ROOT" \
  "log_root=$LOG_ROOT" \
  "evidence_output=$EVIDENCE_OUTPUT" \
  "allocation_log=$ALLOCATION_LOG"
