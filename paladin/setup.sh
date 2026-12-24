#!/bin/sh
# Starts Paladin 1.0.0's default network (3 Besu and 3 Paladin nodes) inside one Docker container.
# Needs Docker only. The ports open on this computer only. Remove it with: docker rm -f -v paladin-test
# Run from an empty folder. Git Bash on Windows: export MSYS_NO_PATHCONV=1 first.
set -e
HERE=$(pwd -W 2>/dev/null || pwd)
K="docker exec paladin-test kubectl"

# Paladin's official charts, written out as plain files
docker run --rm -v "$HERE:/w" -w /w --entrypoint sh alpine/helm:3.17.0 -c '
  helm repo add paladin https://LFDT-Paladin.github.io/paladin
  helm repo add jetstack https://charts.jetstack.io
  helm template paladin-crds paladin/paladin-operator-crd --version 1.0.0 --include-crds > crds.yaml
  helm template cert-manager jetstack/cert-manager --version v1.16.1 -n cert-manager --set crds.enabled=true > cert-manager.yaml
  helm template paladin paladin/paladin-operator --version 1.0.0 -n paladin --include-crds > operator.yaml'

PORTS=""
for p in 31545 31548 31645 31648 31745 31748; do PORTS="$PORTS -p 127.0.0.1:$p:$p"; done
docker run -d --name paladin-test --privileged --memory 7g --memory-swap 9g $PORTS \
  rancher/k3s:v1.31.5-k3s1 server --disable=traefik,metrics-server,servicelb
until $K get nodes 2>/dev/null | grep -q " Ready"; do sleep 2; done
for f in crds cert-manager operator; do docker cp "$f.yaml" "paladin-test:/tmp/$f.yaml"; done

$K create ns cert-manager
$K create ns paladin
$K apply --server-side -f /tmp/crds.yaml
$K apply --server-side -f /tmp/cert-manager.yaml
$K -n cert-manager rollout status deploy/cert-manager-webhook --timeout=180s
# The certificate service needs a moment after it reports ready, so send it a harmless dry run until it accepts one.
until docker exec -i paladin-test kubectl apply --dry-run=server -f - >/dev/null 2>&1 <<'EOF'
{"apiVersion": "cert-manager.io/v1", "kind": "Issuer", "metadata": {"name": "probe", "namespace": "paladin"},
 "spec": {"selfSigned": {}}}
EOF
do sleep 3; done
$K apply --server-side -n paladin -f /tmp/operator.yaml
until [ "$($K -n paladin get pods --no-headers | grep paladin-node | grep -c 2/2)" = 3 ]; do sleep 5; done
$K -n paladin get pods
