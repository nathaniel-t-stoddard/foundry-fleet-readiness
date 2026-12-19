#!/usr/bin/env bash
# Install the Helm chart on a throwaway kind cluster and run its smoke test.
#   KEEP=1       keep the cluster afterwards (default: delete it)
#   SKIP_BUILD=1 reuse fleet-readiness-{api,web}:kind images already built
#   DEADLINE=900 overall limit in seconds; a watchdog stops the run and the cluster is deleted
set -euo pipefail
cd "$(dirname "$0")/../.."
CLUSTER="${CLUSTER:-fleet-readiness}"
NS=fleet
TAG=kind
DEADLINE="${DEADLINE:-900}"

# Watchdog: signal this script, then stop whatever command it is waiting on, so a hung step
# cannot block the trap below (bash runs traps only after the foreground command returns).
( sleep "$DEADLINE"; echo "smoke test hit its ${DEADLINE}s deadline" >&2; kill -TERM $$; pkill -TERM -P $$ ) 2>/dev/null &
WATCHDOG=$!

cleanup() {
  pkill -P "$WATCHDOG" 2>/dev/null || true
  kill "$WATCHDOG" 2>/dev/null || true
  [[ "${KEEP:-0}" == 1 ]] || kind delete cluster --name "$CLUSTER" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 124' INT TERM

step() { printf '\n[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

if [[ "${SKIP_BUILD:-0}" != 1 ]]; then
  step "building images"
  docker build -q -t "fleet-readiness-api:$TAG" -f backend/Dockerfile .
  docker build -q -t "fleet-readiness-web:$TAG" --build-arg NEXT_PUBLIC_API_URL=http://localhost:8101 frontend
fi

step "creating cluster $CLUSTER"
kind get clusters 2>/dev/null | grep -qx "$CLUSTER" || kind create cluster --name "$CLUSTER" --wait 120s

step "loading images"
kind load docker-image --name "$CLUSTER" "fleet-readiness-api:$TAG" "fleet-readiness-web:$TAG"

step "installing chart"
helm upgrade --install fleet infra/helm/fleet-readiness -n "$NS" --create-namespace \
  --set api.image.repository=fleet-readiness-api --set api.image.tag="$TAG" --set api.image.pullPolicy=Never \
  --set web.image.repository=fleet-readiness-web --set web.image.tag="$TAG" --set web.image.pullPolicy=Never \
  --set api.replicas=1 --set web.replicas=1 \
  --wait --timeout 8m

kubectl -n "$NS" get pods
step "running helm test"
helm test fleet -n "$NS" --logs --timeout 3m

restarts=$(kubectl -n "$NS" get pods -l app.kubernetes.io/component=api -o jsonpath='{.items[*].status.containerStatuses[*].restartCount}')
step "kind smoke test passed (api container restarts: ${restarts:-0})"
