#!/usr/bin/env bash
# Runs the three tests in this folder on a local copy of Rayls' public Enygma code, and saves
# the output of each beside it. The two auditor tests run three times, the 30 payments once.
# Everything listens on this machine only and is stopped at the end. Takes about 4 minutes.
# If the script itself is killed with kill -9, stop what still listens on 8545 and 8082 yourself.
#
# Needs Linux, Node 22, Go 1.25 or newer, clang, 4 GB of free memory, and Rayls' code
# with the key files it keeps in Git LFS:
#   git clone https://github.com/raylsnetwork/Enygma.git
#   git -C Enygma checkout a2f3930b574609e384463b1510ef6755fcc4de03
#   git -C Enygma lfs pull
#   bash run.sh Enygma
# I did not run the lfs step myself. My copy already had the key files this test uses, and
# their sha256 matches the list in the repo.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
E="$(cd "${1:?usage: bash run.sh <folder with the Enygma code>}" && pwd)"
COMMIT=a2f3930b574609e384463b1510ef6755fcc4de03
LOG="$(mktemp -d)"
export GOTOOLCHAIN=auto CC=/usr/bin/clang

[ "$(git -C "$E" rev-parse HEAD)" = "$COMMIT" ] || { echo "the code is not at commit $COMMIT"; exit 1; }
busy() { ss -ltn | grep ":$1 " > /dev/null; }
for port in 8545 8082; do ! busy "$port" || { echo "port $port is already in use"; exit 1; }; done

# Each service gets its own process group, so stopping it stops its children too.
groups=()
TESTS="$E/enygma_retail_payments/test"
stop() { rm -f "$TESTS"/zz_{key_change,registry_move,known_payer}_test.go; for g in "${groups[@]}"; do kill -- "-$g" 2>/dev/null || true; done; }
trap stop EXIT
start() { # port, command
  local port="$1"; shift
  setsid "$@" > "$LOG/$port.txt" 2>&1 &
  groups+=("$!")
  for _ in $(seq 60); do busy "$port" && return; sleep 1; done
  echo "nothing came up on port $port"; tail -20 "$LOG/$port.txt"; exit 1
}

cd "$E/enygma_dvp"
[ -d node_modules ] || npm ci --no-audit --no-fund > "$LOG/npm.txt"
start 8545 env NODE_OPTIONS=--max-old-space-size=3072 node_modules/.bin/hardhat node --hostname 127.0.0.1 --port 8545
cd "$E/enygma_retail_payments"
bash setup.sh > "$LOG/setup.txt" 2>&1 || { tail -30 "$LOG/setup.txt"; exit 1; }
cd gnark_circuits
go build -o "$LOG/prover" ./cmd/server
start 8082 env GNARK_BIND_HOST=127.0.0.1 "$LOG/prover"

cd "$TESTS"
for name in key_change registry_move known_payer; do cp "$HERE/${name}_test.go" "zz_${name}_test.go"; done
run() { # name, test, how many times
  local out="$HERE/$1.txt"
  {
    echo "code: github.com/raylsnetwork/Enygma at $COMMIT"
    echo "run:  $(date -u +%Y-%m-%dT%H:%M:%SZ), $(go version | cut -d' ' -f3), local Hardhat chain"
    # the prover's client prints every raw proof, which is left out of the log
    go test -run "^$2\$" -v -count="$3" -timeout 400s 2>&1 | grep -v 'Response from /proof/'
  } | tee "$out" || true
  [ "$(grep -c "^--- PASS: $2 " "$out")" = "$3" ] || { echo "$2 did not pass every time"; exit 1; }
}
run key_change TestAuditorKeyChange 3
run registry_move TestRegistryMove 3
run known_payer TestPaymentNamesNobody 1
rm -rf "$LOG"
echo "every run passed"
