#!/bin/bash
# Local three-bank Rayls Private Network. Bank A issues an Enygma token.
# Test keys only: every key here is the public Anvil development key.
set -u
C=${C:-three-contracts-1}
SYM=${1:?symbol}
hh() { docker exec "$C" timeout 110 npx hardhat "$@" 2>&1 | tr -d '\r' | sed 's/\x1b\[[0-9;?]*[a-zA-Z]//g' | grep -vE '^\s*$|^[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏ ]+$' | tail -8 | cut -c1-220; }
echo "== deploy on Bank A"; OUT=$(hh tokens:enygma:deploy --pn A --name "Bank A Deposit" --symbol "$SYM"); echo "$OUT"
ADDR=$(echo "$OUT" | grep -oE 'Address 0x[0-9a-fA-F]{40}' | head -1 | cut -d' ' -f2); [ -n "$ADDR" ] || { echo "no address, stopping"; exit 1; }
echo "$ADDR" > /tmp/three_token_$SYM
echo "== register";     hh tokens:register --pn A --token-address "$ADDR"
echo "== authorise";    hh tokens:approve-pn --pn A --token-address "$ADDR"
echo "== submit to Hub"; hh submitTokenToHub --pn A --token-address "$ADDR"
