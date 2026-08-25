#!/bin/bash

# Submit one current plan04 scenario from a Miyabi login host.

set -eEuo pipefail
trap 'echo "[ERROR] plan04 submission failed at line $LINENO" >&2' ERR

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/../../.." && pwd -P)"
SCENARIO="${1:-}"

case "$SCENARIO" in
  baseline)
    EXPERIMENT_ID=0
    CONFIG=
    ;;
  normal)
    EXPERIMENT_ID=1
    CONFIG="$SCRIPT_DIR/experiment.yaml"
    ;;
  stagger_4_4)
    EXPERIMENT_ID=2
    CONFIG="$SCRIPT_DIR/experiment.yaml"
    ;;
  stagger_3_3_2)
    EXPERIMENT_ID=3
    CONFIG="$SCRIPT_DIR/experiment.yaml"
    ;;
  learner_failure_simultaneous)
    EXPERIMENT_ID=4
    CONFIG="$SCRIPT_DIR/experiment.yaml"
    ;;
  learner_failure_staggered)
    EXPERIMENT_ID=5
    CONFIG="$SCRIPT_DIR/experiment.yaml"
    ;;
  syncer_failureous)
    EXPERIMENT_ID=6
    CONFIG="$SCRIPT_DIR/experiment.yaml"
    ;;
  dual_syncer)
    EXPERIMENT_ID=7
    CONFIG="$SCRIPT_DIR/experiment.yaml"
    ;;
  *)
    echo "Usage: bash do_experiments/full_protocol/experiment04/submit.sh SCENARIO" >&2
    echo "SCENARIO: baseline, normal, stagger_4_4, stagger_3_3_2," >&2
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

if [[ "$SCENARIO" == baseline ]]; then
  PROJECT_ROOT="$PROJECT_ROOT" exec \
    bash "$PROJECT_ROOT/torch_ddp_baselines/scripts/miyabi/submit_5000steps.sh"
fi

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
PBS_SCRIPT="$SCRIPT_DIR/run_experiment.pbs"
QUEUE=regular-g
WALLTIME=00:25:00
TIMEOUT_SECONDS=1380

test -x "$PYTHON_BIN"
test -f "$CONFIG"
test -f "$PBS_SCRIPT"
command -v qsub >/dev/null
command -v rg >/dev/null

bash -n "$PROJECT_ROOT"/scripts/miyabi/agent/*.pbs
bash -n "$PBS_SCRIPT"
for pbs_script in "$PROJECT_ROOT"/scripts/miyabi/agent/*.pbs "$PBS_SCRIPT"; do
  group_directive="$(rg -N '^#PBS -W group_list=' "$pbs_script")"
  if [[ "$group_directive" != '#PBS -W group_list=xg24i002' ]]; then
    echo "Invalid PBS group directive in $pbs_script: $group_directive" >&2
    exit 2
  fi
done
if [[ -n "$(git -C "$PROJECT_ROOT" status --porcelain)" ]]; then
  echo "Commit the isolated Spec 02 candidate before Miyabi submission." >&2
  exit 2
fi
SOURCE_COMMIT="$(git -C "$PROJECT_ROOT" rev-parse HEAD)"
GLOBAL_DATA_CACHE_ROOT="$PROJECT_ROOT/.cache/fs_diloco/data/spec02"
if [[ -e "$GLOBAL_DATA_CACHE_ROOT" ]]; then
  echo "Experiment 04 cold run requires an absent global data cache root." >&2
  exit 2
fi
show_quota

STAMP="$(date +%Y%m%d_%H%M%S)"
RUN_ID="plan04_e${EXPERIMENT_ID}_${SCENARIO}_${STAMP}"
RUN_ROOT="$PROJECT_ROOT/runs/full_protocol/$RUN_ID"
LOG_ROOT="$PROJECT_ROOT/logs/plan04/$RUN_ID"
SUPERVISOR_LOG="$PROJECT_ROOT/logs/plan04/${RUN_ID}_supervisor.log"
EVIDENCE_OUTPUT="$PROJECT_ROOT/reports/DOING/spec02/artifacts/${STAMP}_e${EXPERIMENT_ID}_${SCENARIO}.json"
for value in \
  "$PROJECT_ROOT" "$PYTHON_BIN" "$CONFIG" "$SCENARIO" "$RUN_ID" "$SOURCE_COMMIT" \
  "$GLOBAL_DATA_CACHE_ROOT" "$RUN_ROOT" "$LOG_ROOT" "$EVIDENCE_OUTPUT"; do
  if [[ "$value" == *","* || "$value" == *"="* || "$value" == *$'\n'* || "$value" == *$'\r'* ]]; then
    echo "PBS variable value contains an unsupported character: $value" >&2
    exit 2
  fi
done
if [[ -e "$RUN_ROOT" || -e "$LOG_ROOT" || -e "$EVIDENCE_OUTPUT" ]]; then
  echo "Generated run, log, or evidence path already exists." >&2
  exit 2
fi
mkdir -p "$PROJECT_ROOT/logs/plan04" "$PROJECT_ROOT/reports/DOING/spec02/artifacts"

PBS_VARIABLES="PROJECT_ROOT=$PROJECT_ROOT,PYTHON_BIN=$PYTHON_BIN,CONFIG=$CONFIG,SCENARIO=$SCENARIO,RUN_ID=$RUN_ID,SOURCE_COMMIT=$SOURCE_COMMIT,RUN_ROOT=$RUN_ROOT,LOG_ROOT=$LOG_ROOT,EVIDENCE_OUTPUT=$EVIDENCE_OUTPUT,TIMEOUT_SECONDS=$TIMEOUT_SECONDS"
SUPERVISOR_JOB_ID="$(
  qsub \
    -q "$QUEUE" \
    -l "walltime=$WALLTIME" \
    -o "$SUPERVISOR_LOG" \
    -v "$PBS_VARIABLES" \
    "$PBS_SCRIPT"
)"
if [[ -z "$SUPERVISOR_JOB_ID" ]]; then
  echo "qsub returned no supervisor job ID." >&2
  exit 1
fi

printf '%s\n' \
  "supervisor_job_id=$SUPERVISOR_JOB_ID" \
  "experiment_id=$EXPERIMENT_ID" \
  "scenario=$SCENARIO" \
  "run_id=$RUN_ID" \
  "source_commit=$SOURCE_COMMIT" \
  "run_root=$RUN_ROOT" \
  "log_root=$LOG_ROOT" \
  "evidence_output=$EVIDENCE_OUTPUT" \
  "supervisor_log=$SUPERVISOR_LOG"
