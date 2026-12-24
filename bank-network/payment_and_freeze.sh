#!/bin/bash
# One payment from Bank A to a brand-new wallet at Bank B, then the same with the token frozen for Bank B, then unfrozen.
# Local three-bank Rayls Private Network, public development keys, test tokens.
# Usage: payment_and_freeze.sh SYMBOL RESOURCE_ID OUTDIR
set -u
SYM=$1; RID=$2; OUT=$3; C=three-contracts-1; B_ID=12346
hh() { docker exec -e PRIVACY_NODE_A_CHAIN_ID=12345 -e PRIVACY_NODE_B_CHAIN_ID=$B_ID "$C" timeout 60 npx hardhat "$@" 2>&1 | tr -d '\r' | sed 's/\x1b\[[0-9;?]*[a-zA-Z]//g' | grep -vE '^\s*$|^[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏ ]+$' | tail -4 | cut -c1-200; }
head_of() { python -c "import hub_view as h,sys; print(int(h.rpc(sys.argv[1],'eth_blockNumber',[]),16))" "$1"; }
bal() { hh tokens:enygma:get-balance --pn B --symbol "$SYM" --address "$1" | tail -1; }
send() { hh tokens:enygma:send-cross --symbol "$SYM" --pnorigin A --pndest B --to "$1" --amount "$2"; }
docker ps --filter name=three- --format '{{.Names}} {{.Image}}' | sort > "$OUT/network.txt"
R=0x$(python -c "import secrets;print(secrets.token_hex(20))")
H0=$(head_of http://127.0.0.1:3445); B0=$(head_of http://127.0.0.1:28546)
echo "wallet at Bank B: $R"; echo "before: $(bal $R)"
echo "== payment of 4242.1717"; T0=$(date +%s); send $R 4242.1717; echo "$(( $(date +%s) - T0 ))s: the send command finished"
for i in $(seq 8); do X=$(bal $R); echo "$(( $(date +%s) - T0 ))s after starting to send: $X"; echo "$X" | grep -q 4242 && break; sleep 2; done
H1=$(head_of http://127.0.0.1:3445); B1=$(head_of http://127.0.0.1:28546)
echo "{\"recipient\": \"$R\", \"hub_blocks\": [$((H0+1)), $H1], \"bank_b_blocks\": [$((B0+1)), $B1]}" > "$OUT/run.json"
echo "== freeze the token for Bank B"; hh freeze-token --resource-id "$RID" --participants $B_ID
echo "== payment of 77.25 while frozen"; send $R 77.25; sleep 20; echo "20s later: $(bal $R)"
echo "== unfreeze"; hh unfreeze-token --resource-id "$RID" --participants $B_ID
sleep 5; echo "after unfreezing, nothing re-sent: $(bal $R)"
echo "== payment of 55.5 after unfreezing"; send $R 55.5; sleep 15; echo "15s later: $(bal $R)"
