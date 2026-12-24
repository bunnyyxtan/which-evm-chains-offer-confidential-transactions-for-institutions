#!/usr/bin/env bash
# Starts a fresh local Tempo main chain and one Tempo zone in Docker, for zone.py. Needs Docker and about 3 GB of free
# memory. Remove it all with: docker rm -f -v tz-zone tz-l1 && docker network rm tz-demo
set -euo pipefail
export MSYS_NO_PATHCONV=1  # stops Git Bash on Windows from rewriting the paths inside the containers

FOUNDRY=ghcr.io/foundry-rs/foundry:nightly-e0d6316aac2da0abe0b29af502138629b30172f9
ZONE=ghcr.io/tempoxyz/tempo-zone@sha256:536e31c0de7315bfc35829d925767295d2e4b8a265cf14a4770b5b6e35cf6b9a  # 0.6.0-dev, a1c1678

answers() {  # answers <container-side address>, waits until a chain replies
  for _ in $(seq 120); do
    docker exec tz-l1 cast block-number --rpc-url "$1" >/dev/null 2>&1 && return
    sleep 0.5
  done
  echo "no answer from $1" >&2
  exit 1
}

docker rm -f -v tz-zone tz-l1 >/dev/null 2>&1 || true  # what an earlier run of this script left
docker network rm tz-demo >/dev/null 2>&1 || true
docker network create tz-demo >/dev/null

# The main chain, from Foundry. One block a second, and a block counts as final two blocks later. T15 is the next version
# of Tempo's rules. The zone's dev mode already runs on it, and the two have to match.
docker run -d --name tz-l1 --network tz-demo --memory 1g -e FOUNDRY_DISABLE_NIGHTLY_WARNING=1 -p 127.0.0.1:38545:8545 \
  --entrypoint anvil "$FOUNDRY" --network tempo --hardfork T15 --block-time 1 --slots-in-an-epoch 1 --host 0.0.0.0 --port 8545 >/dev/null
answers http://localhost:8545

# Real Tempo keeps the hashes of recent blocks in a standard contract (EIP-2935), and a zone settles against it. Foundry's
# local chain leaves that contract out, so this puts a stand-in there, nine bytes that answer with the BLOCKHASH instruction.
docker exec tz-l1 cast rpc anvil_setCode 0x0000F90827F1C53a10cb7A02335B175320002935 0x5f35405f5260205ff3 \
  --rpc-url http://localhost:8545 >/dev/null

# The zone, in the dev mode of Tempo's own software. It first creates the zone on the main chain.
# 38544 is the server users get, which asks for a signed pass. 39545 is the operator's own port, which does not.
docker run -d --name tz-zone --network tz-demo --memory 2500m -p 127.0.0.1:38544:8544 -p 127.0.0.1:39545:9545 "$ZONE" \
  dev --l1.rpc-url ws://tz-l1:8545 --datadir /tmp/zone --http.addr 0.0.0.0 --http.port 9545 --redacted-rpc.port 8544 \
  -- --zone.batch-interval-blocks 10 >/dev/null
answers http://tz-zone:9545

echo "ready"
