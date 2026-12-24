#!/usr/bin/env bash
# What the supervisor's own database holds about the payments of one run.
# Usage: bash supervisor_view.sh run > run/supervisor.txt
set -euo pipefail
R=$(python -c "import json,sys;print(json.load(open(sys.argv[1]+'/run.json'))['recipient'])" "$1")
q(){ docker exec three-postgres-1 psql -U governance -d governance -c "$1"; }
echo "Payments to the wallet used in this run, from the governance service's database"
q "select from_chain_id, to_chain_id, amount, \"from\", \"to\", is_processed from transactions where lower(\"to\")=lower('$R') order by created_at"
echo "The freeze and the unfreeze of this run (action 1 = freeze, 0 = unfreeze, newest first)"
q "select chain_id, action, block_number, created_at from token_freeze_audits order by created_at desc limit 2"
