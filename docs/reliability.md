# 4: Reliability & Fault Tolerance

How the API keeps working, and keeps money correct, when connections drop or a CockroachDB node stops.

## 1. Layers of protection

| Layer | Where | What it protects against |
| :--- | :--- | :--- |
| **Idempotency keys** | `app/transfers.py`, table `idempotency_keys` | A client re-sending a request (timeout, 503, lost response) moving money twice |
| **Connection pool** | `app/database.py` (`psycopg_pool`) | Cost of opening connections; bounded load on the database |
| **Pool self-healing** | `check=check_connection`, `max_lifetime`, `reconnect_timeout` | Handing a dead connection to a request; connections pinned to one node forever |
| **HAProxy failover** | `haproxy/haproxy.cfg` | Routing new connections to a stopped node |
| **libpq multi-host fallback** | `DATABASE_FALLBACK_HOSTS` | HAProxy itself being unreachable |
| **Transaction retry** | `app/retry.py` | Serialization failures and connections lost mid-transaction |
| **Safe errors** | `app/main.py` handlers | Raw driver errors reaching the client: always `503` + `Retry-After: 1` |

## 2. Idempotency (no duplicate operations)

`POST /transfers` requires an `Idempotency-Key: <uuid>` header. Inside the same SERIALIZABLE transaction as the money movement, the API:

1. looks up the key. Same key + same request fingerprint (SHA-256 of from, to, amount, currency) returns the **stored receipt** with `Idempotent-Replayed: true`. Same key + different body returns `409 idempotency_key_reused`.
2. otherwise inserts the key, the transfer, both balance updates, both ledger entries and the stored response, all in one commit.

Two requests racing with the same key both try to insert the key; one wins, the other gets a unique violation (`23505`), is retried by the gateway, and then replays the winner's receipt. Result: exactly one transfer (tested in `tests/test_database_flow.py` and `loadtest/concurrency_tests.py`).

Rejected transfers (insufficient funds etc.) roll back completely, including the key, so the same key can be reused after the cause is fixed.

Demo: `python tools/idempotent_client.py --sends 5` sends one key five times and checks that only one transfer exists.

## 3. Connection pooling

Built in `build_pool()` with `psycopg_pool.ConnectionPool` and `CrdbConnection`:

| Setting | Value (env var) | Purpose |
| :--- | :--- | :--- |
| `min_size` / `max_size` | 2 / 20 (`POOL_MIN_SIZE`, `POOL_MAX_SIZE`) | Bounded connections per API process |
| `timeout` | 10 s (`POOL_TIMEOUT_SECONDS`) | Max wait for a free connection, then `503 database_unavailable` |
| `check` | `ConnectionPool.check_connection` | Runs a cheap query when a connection is borrowed; broken ones are discarded and replaced |
| `max_lifetime` | 900 s (`POOL_MAX_LIFETIME_SECONDS`) | Connections are recycled, so they re-balance across nodes after a node returns |
| `max_idle` | 120 s (`POOL_MAX_IDLE_SECONDS`) | Idle connections above `min_size` are closed |
| `reconnect_timeout` | 30 s (`POOL_RECONNECT_TIMEOUT_SECONDS`) | The pool keeps trying to reconnect in the background after losing the database |
| `connect_timeout` | 5 s (`DB_CONNECT_TIMEOUT_SECONDS`) | A dead node fails fast instead of hanging a request |
| TCP keepalives | idle 15 s, interval 10 s, 3 probes | A node killed without closing its sockets is detected in under a minute |

`GET /health/pool` returns live pool statistics (`pool_size`, `pool_available`, `requests_waiting`, `connections_lost`, ...).

## 4. Connection failures, reconnection and failover

What happens when `docker stop roach3` runs while requests are in flight:

1. HAProxy's health check (`GET /health?ready=1`, every 2 s, 2 failures) marks `roach3` down within about 4 s and, because of `on-marked-down shutdown-sessions`, closes the sessions that were going to it.
2. A request that was using one of those connections fails with `psycopg.OperationalError`. `TransactionGateway` takes a **new** connection (the pool discards the dead one via `check_connection`; HAProxy sends the new one to a live node) and re-runs the whole transaction after an exponential, jittered pause.
3. Whether it re-runs depends on how far the transaction got:

| Situation | Action |
| :--- | :--- |
| Connection lost before `COMMIT` was sent | Always retry (the server rolls back an unfinished transaction) |
| Connection lost during `COMMIT`, or `40003` | Retry only if replay is safe (transfers: yes, protected by the idempotency key; `POST /accounts`: no, returns `503`) |
| `40001` / `40P01` | Always retry |
| Retry budget (`TX_MAX_ATTEMPTS`, default 8) used up | `503 transaction_retry_exhausted` with `Retry-After: 1`; the client retries with the **same** key |
| No connection within the pool timeout | `503 database_unavailable` with `Retry-After: 1` |

4. If HAProxy itself is down, new connections still succeed when `DATABASE_FALLBACK_HOSTS` is set (the API compose file sets it to the three nodes): libpq tries the listed hosts in order.
5. When the node comes back, `max_lifetime` recycling gradually brings connections back to it.

Note: the previous `ResilientPoolManager` class was removed. It duplicated the gateway's retry logic and could not be used safely as a context manager around caller code.

## 5. Tests

| Test | Needs cluster | Shows |
| :--- | :--- | :--- |
| `tests/test_reliability.py` | No | Fallback connection string, pool self-healing settings, gateway recovers from dead connections, gives up with 503 |
| `tests/test_retry.py` | No | Every retry/rollback decision |
| `tests/test_database_flow.py` | Yes | Idempotent replay, key reuse, races, rollbacks |
| `python tools/idempotent_client.py` | Yes (API running) | Re-sending one key never duplicates a transfer |
| `python tools/recovery_test.py --seconds 90` | Yes | Continuous transfers while a node is stopped, then a consistency audit |

### Running the node-failure recovery test

```bash
# terminal 1 (API and cluster already running)
python tools/recovery_test.py --api http://localhost:8000 --seconds 90

# terminal 2
docker stop roach3      # at about 20 s
docker start roach3     # at about 60 s
```

The script prints the outcome of every logical transfer, the seconds with zero successful transfers, and a final audit: total money conserved, debits equal credits, no negative balance, and the number of committed transfers matches the number acknowledged. Paste its output and the HAProxy stats screenshot (`http://localhost:8404`) into the report.

### Results from the real cluster (fill in after running)

| Item | Value |
| :--- | :--- |
| Requests acknowledged (`ok`) | |
| Client retried after 503 / connection error | |
| Seconds with zero successes while the node was down | |
| Money conserved / debits == credits | |
| Final result (PASS/FAIL) | |
