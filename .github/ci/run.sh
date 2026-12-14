#!/bin/bash
# Usage: run.sh default|persist|secure   (runs one scenario on a fresh cluster)
S=$1
mkdir -p results
R=results/$S.txt
L=results/$S.log
: > "$R"; : > "$L"
API=http://localhost:8000
BASE="-f docker-compose.yml -f docker-compose.api.yml"

check() {  # check "name" command...
  local name=$1; shift
  echo "===== $name =====" >> "$L"
  if "$@" >> "$L" 2>&1; then echo "PASS  $name" | tee -a "$R"; else echo "FAIL  $name" | tee -a "$R"; fi
}
wait_api() {
  for _ in $(seq 1 90); do curl -fs $API/health && return 0; sleep 2; done
  return 1
}
start_plain() {
  bash scripts/start-cluster.sh && [ "$(docker wait crdb-init)" = "0" ] &&
  docker compose $BASE up -d --build api && wait_api
}
account_id() { python -c 'import sys,json; print(json.load(sys.stdin)["account_id"])'; }

case $S in
default)
  check "cluster and API start" start_plain
  check "verify-cluster script" bash scripts/verify-cluster.sh
  no_skips() { pytest -rfEs 2>&1 | tee /tmp/pytest.txt; local rc=${PIPESTATUS[0]}; tail -n 1 /tmp/pytest.txt >> "$R"; [ "$rc" = 0 ] && ! grep -q skipped /tmp/pytest.txt; }
  check "pytest (none skipped)" no_skips
  check "idempotent client" python tools/idempotent_client.py --api $API --sends 5
  check "concurrency tests" python loadtest/concurrency_tests.py --api $API
  check "purge expired keys" python tools/purge_expired_keys.py
  failover() {
    python tools/recovery_test.py --api $API --seconds 100 > /tmp/recovery.txt 2>&1 & local pid=$!
    sleep 20
    bash scripts/failover-leaseholder.sh; local script=$?
    wait $pid; local audit=$?
    cat /tmp/recovery.txt
    grep -E "longest pause|seconds with zero|RESULT" /tmp/recovery.txt >> "$R"
    [ $script = 0 ] && [ $audit = 0 ]
  }
  check "leaseholder failover" failover
  ;;
persist)
  export CRDB_STORE=/cockroach/cockroach-data
  check "cluster and API start (disk store)" start_plain
  id=$(curl -s -X POST $API/accounts -H 'Content-Type: application/json' -d '{"owner_name":"persist","opening_balance":"123.45"}' | account_id)
  check "restart after 'docker compose down'" bash -c "docker compose $BASE down"
  check "cluster and API start again" start_plain
  survived() { local out; out=$(curl -s "$API/accounts/$id"); echo "$out"; echo "$out" | grep -q '123.45'; }
  check "account and balance survived the restart" survived
  ;;
secure)
  export BANK_API_KEY=$(openssl rand -hex 24) CRDB_AUTH=--certs-dir=/certs
  echo "::add-mask::$BANK_API_KEY"
  SEC="$BASE -f docker-compose.secure.yml"
  start_secure() { docker compose $SEC up -d --build && [ "$(docker wait crdb-init)" = "0" ] && wait_api; }
  check "TLS cluster and API start" start_secure
  code() { curl -s -o /dev/null -w '%{http_code}' -X POST $API/accounts -H 'Content-Type: application/json' "$@" -d '{"owner_name":"tls","opening_balance":"5.00"}'; }
  check "request without API key is refused (401)" bash -c "[ $(code) = 401 ]"
  check "request with API key works (201)" bash -c "[ $(code -H "X-API-Key: $BANK_API_KEY") = 201 ]"
  check "idempotent client with key" python tools/idempotent_client.py --api $API --sends 5
  plain_refused() { ! docker exec roach1 /cockroach/cockroach sql --insecure --host=roach1:26257 -e "SELECT 1"; }
  check "connection without TLS is refused" plain_refused
  ;;
esac

{ docker compose ps -a; for c in crdb-init haproxy banking-api roach1; do echo "--- $c ---"; docker logs --tail 60 $c; done; } >> "$L" 2>&1
! grep -q ^FAIL "$R"
