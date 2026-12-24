#!/bin/sh
# Starts Prividium Core, the public permission gate, in front of a local ZKsync OS chain, then runs gate.mjs against it.
# Needs Docker and git, about 3 GB of memory and 5 minutes. No port is opened on this computer.
# Run it from an empty folder: sh <this folder>/setup.sh. Git Bash on Windows: export MSYS_NO_PATHCONV=1 first.
# Remove it with: docker rm -f -v pv-api pv-l2 pv-l1 pv-db && docker network rm pv-demo
set -e
DEMO=$(cd "$(dirname "$0")" && { pwd -W 2>/dev/null || pwd; })
HERE=$(pwd -W 2>/dev/null || pwd)
ZK="$HERE/kit/dev/zksyncos"

wait_for() { # what, then a command that succeeds once it is there. Gives up after 5 minutes.
  what=$1; shift
  for _ in $(seq 150); do "$@" >/dev/null 2>&1 && return; sleep 2; done
  echo "$what did not start" >&2; exit 1
}

fetch() { # repository, commit, folder, then the paths to keep
  git init -q "$3"
  git -C "$3" fetch -q --depth 1 "https://github.com/matter-labs/$1.git" "$2"
  repo=$3; shift 3
  git -C "$repo" -c core.autocrlf=false checkout -q FETCH_HEAD -- "$@"
}
fetch prividium-core 4f1347d8b42928777afad8902300037e3fbf54e5 core .
fetch local-prividium 634d99fd8de328fc289c774de8e92488fc9f930d kit dev/zksyncos dev/interop-setup/scripts/lib/test-token.ts

docker network create pv-demo
docker run -d --name pv-db --network pv-demo --memory 512m -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=prividium_api \
  postgres:18@sha256:5bf055c7e002b432aea71501b03b09c53097f68e4456a87529efb48637fae579

# The Ethereum stand-in, with the options of the kit's docker-compose-deps.yaml
docker run -d --name pv-l1 --network pv-demo --network-alias l1 --memory 1500m --user root --tmpfs /home/foundry/l1state \
  -v "$ZK/l1-state.json.gz:/l1-state.json.gz:ro" -v "$ZK/start-anvil.sh:/start-anvil.sh:ro" \
  --entrypoint bash ghcr.io/foundry-rs/foundry:v1.8.4 /start-anvil.sh 5010 --state=/home/foundry/l1state/state.json \
  --state-interval 60 --preserve-historical-states --max-persisted-states 512 --block-time 12 --mixed-mining --slots-in-an-epoch 10
wait_for 'the Ethereum stand-in' docker exec pv-l1 bash /start-anvil.sh healthcheck 5010

# The chain. The kit names v0.24.11, which is not public, so this is the newest version that is.
docker run -d --name pv-l2 --network pv-demo --network-alias zksyncos --memory 3500m --user root -w /app \
  -e L1_PROVIDER_RPC_URL=http://l1:5010 \
  -v "$ZK/config.yaml:/app/config/config.yaml:ro" -v "$ZK/genesis.json:/app/config/genesis.json:ro" \
  --entrypoint /usr/bin/tini ghcr.io/matter-labs/zksync-os-server:v0.24.5 -- zksync-os-server --config /app/config/config.yaml
wait_for 'the chain' docker exec pv-l1 cast chain-id --rpc-url http://zksyncos:3050

# The gate, with its own sample settings. Only the addresses of the database and the chain change, wallet sign-in is the
# one way in, and the test-coin faucet is off.
docker run -d --name pv-api --network pv-demo --memory 2g \
  node:22-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e sleep infinity
docker cp core/. pv-api:/app
docker exec -w /app pv-api sh -c '
  set -e
  npm i -g --silent pnpm@10.28.1
  pnpm install --frozen-lockfile --ignore-scripts --reporter=silent
  pnpm --filter @repo/prividium-sdk build
  pnpm --filter @repo/permissions-api run export-openapi-spec
  cd apps/permissions-api
  grep -v "^OIDC\|^DATABASE_URL\|^SEQUENCER_RPC_URL\|^AUTH_METHODS\|^FAUCET_ENABLED" .env.example > .env
  echo "DATABASE_URL=postgres://postgres:postgres@pv-db:5432/prividium_api
SEQUENCER_RPC_URL=http://zksyncos:3050
AUTH_METHODS=crypto_native
FAUCET_ENABLED=false" >> .env
  pnpm -s db:migrate
  pnpm -s db:seed'
docker exec -d -w /app/apps/permissions-api pv-api sh -c 'exec node_modules/.bin/tsx src/main.ts > /tmp/gate.log 2>&1'
wait_for 'the gate' docker exec pv-api grep -q "Server listening on port" /tmp/gate.log

docker exec pv-api mkdir -p /demo
docker cp kit pv-api:/demo/kit
docker cp "$DEMO/gate.mjs" pv-api:/demo/gate.mjs
docker exec -w /demo pv-api node gate.mjs kit gate.json
docker cp pv-api:/demo/gate.json gate.json
