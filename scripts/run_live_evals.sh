#!/usr/bin/env bash
# One command for the live evaluation on your AWS account (about 10-20 minutes, a few USD of Bedrock usage).
#   AWS_PROFILE=<profile> ./scripts/run_live_evals.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_REGION=${AWS_REGION:-us-west-2}
python3 -m venv .venv >/dev/null 2>&1 || true
source .venv/bin/activate
pip install -q -r requirements-dev.txt
python data/generate_store.py
pytest -q
MODELS=$(python scripts/preflight.py)
echo "Using: $MODELS"
export $MODELS
mkdir -p evals/results
echo "$MODELS" > evals/results/models.txt
python evals/run_evals.py --label multi-mixed                                   | tail -25
SPECIALIST_MODEL_ID=$SUPERVISOR_MODEL_ID python evals/run_evals.py --label multi-sonnet | tail -25
python evals/run_evals.py --arch single --label single-sonnet                   | tail -25
echo "Done. Results are in evals/results/ (Claude reads them from here)."
