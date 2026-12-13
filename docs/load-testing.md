# 5: Concurrency & Load Testing

All tools talk to the API over HTTP, so they exercise the full path: FastAPI, retry gateway, pool, HAProxy, CockroachDB.

```bash
pip install -r requirements-dev.txt        # needs httpx
python loadtest/concurrency_tests.py       # race-condition scenarios (about 10 s)
python loadtest/load_test.py --sweep 4,8,16,32 --duration 30   # throughput / latency sweep
```

Results are written to `loadtest/results/` as JSON plus a Markdown table.

## 1. Concurrency scenarios (`loadtest/concurrency_tests.py`)

| Scenario | What runs at once | Invariant that must hold |
| :--- | :--- | :--- |
| `parallel_insertions` | 32 threads x 10 account inserts | Every insert succeeds, ids unique, table grows by exactly 320 |
| `overdraft_race` | 40 transfers of 10.00 from an account holding 100.00 | Exactly 10 succeed, 30 get `422 insufficient_funds`, balance ends at 0.00, never negative |
| `opposite_transfers_deadlock` | 100 transfers A to B and B to A | All succeed (no deadlock), total money unchanged, final balances exact |
| `same_idempotency_key_race` | 20 identical requests, one key | One transfer, 19 replays, money moved once |
| `same_key_different_body` | Same key, different amount | `409`, no extra money moved |
| `many_to_many_conservation` | 600 random transfers over 50 accounts, 24 threads | Sum of balances conserved, none negative, total debits equal total credits |

Race conditions would show up as a failed invariant (lost update, overdraft, duplicate transfer, money created or destroyed). Each scenario also prints the histogram of `X-Transaction-Attempts`: attempts above 1 are serialization retries that CockroachDB forced and the gateway absorbed.

## 2. Load test (`loadtest/load_test.py`)

Closed-loop workers (each sends the next request when the previous one finishes) run a mix of requests: by default 70% transfers, 20% account reads, 10% ledger reads (`--mix 70,20,10`).

| Option | Meaning |
| :--- | :--- |
| `--workers N` / `--sweep 4,8,16,32` | Concurrency level(s) |
| `--duration S` | Seconds per level |
| `--accounts N` | Number of accounts to spread over. Fewer accounts means hotter rows and more `40001` retries (try `--accounts 5`) |
| `--haproxy URL` | HAProxy stats URL (default `http://localhost:8404`) |

### What is measured

| Metric | How |
| :--- | :--- |
| Throughput | Requests per second over the run, plus the best single second |
| Latency | mean, p50, p90, p95, p99, max for successful requests, overall and per operation |
| Error rate | Responses that are not 200, 201 or 422 (422 is a business rejection such as insufficient funds, reported separately), plus connection errors |
| Retries | `X-Transaction-Attempts` for transfers: percent needing a retry and the attempt histogram |
| Pool pressure | Peak `pool_size` and `requests_waiting` from `/health/pool` |
| Correctness | Debits equal credits after the run |

### Node utilisation (is every node being used?)

A monitor samples once per second during each run:

- **HAProxy** (`http://localhost:8404/;csv`): new sessions per backend (`roach1`, `roach2`, `roach3`). If the split is roughly even, the load balancer is spreading connections.
- **CockroachDB** (`http://localhost:808x/_status/vars` on the published DB Console ports): SQL queries executed per node during the test, open SQL connections, CPU. Queries run on the *gateway* node a connection lands on, so an even split of `sql_queries_during_test` shows all nodes are doing work.
- **`/health` samples**: which node id served each probe.

Also look at the DB Console (`http://localhost:8081`, Metrics, SQL and Hardware dashboards) and take screenshots during a run for the report.

## 3. Results

Measured on one Windows machine running Docker Desktop (3 CockroachDB v23.1.30 nodes with in-memory stores, HAProxy, one API container), 200 accounts, 30 s per level (`--sweep 4,8,16,32 --duration 30`). Debits equalled credits after every run.

| Workers | Requests | Throughput (req/s) | p50 ms | p95 ms | p99 ms | Error % | Transfers retried % |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 2107 | 70.1 | 70.55 | 88.86 | 101.53 | 0.0 | 0.0 |
| 8 | 2590 | 86.0 | 84.13 | 183.22 | 259.86 | 0.0 | 0.0 |
| 16 | 2515 | 83.3 | 175.35 | 329.69 | 421.65 | 0.0 | 0.0 |
| 32 | 2098 | 68.5 | 351.39 | 641.55 | 820.58 | 0.0 | 0.07 |

Hot-row run (`--workers 16 --duration 30 --accounts 5`): 285 requests, 8.8 req/s, p50 394.52 ms, p95 7107.68 ms, p99 17962.09 ms, error rate 0.351% (one `503`), 31.09% of transfers retried (attempt histogram `{1: 133, 2: 31, 3: 13, 4: 4, 5: 8, 7: 2, 8: 2}`). Debits still equalled credits.

Concurrency scenarios: **6 of 6 passed** (320 unique inserts; exactly 10 of 40 overdraft attempts succeeded; 100 opposite transfers without deadlock, total 10000.00; one transfer and 19 replays for 20 same-key requests; `409` for same key with a different body; 600 random transfers with the sum conserved at 25000).

### Analysis

1. **Where throughput stops growing.** It peaks at 8 workers (about 86 req/s) and then falls (83.3 at 16, 68.5 at 32). Past that point extra workers only queue: p50 rises from 84 ms to 351 ms and p99 from 260 ms to 821 ms. The system is saturated by about 8 concurrent clients on this machine.
2. **Retries vs number of accounts.** With 200 accounts almost no transfer needed a retry (0% to 0.07%). With 5 accounts 31% did, throughput fell to 8.8 req/s and p99 reached about 18 s, because many transactions write the same rows and CockroachDB's SERIALIZABLE isolation aborts conflicting ones (`40001`) so the gateway retries them. Correctness was unaffected.
3. **Is every node used?** Yes. SQL queries per node were close to even (for example 6271 / 7028 / 6918 at 8 workers) and `/health` samples came from all three gateway nodes. CPU was not even: `roach1` used 29-49% against about 10% on the others (and only 3% on `roach2`/`roach3` in the hot-row run) because it holds the leaseholders of the `accounts` ranges, so writes are coordinated there. HAProxy reported 0 new sessions during runs because the pool reuses long-lived connections; sessions were spread evenly (about 6 per node open at the end).
4. **Failed scenarios.** None.
5. **Caveat.** Everything runs on one machine with in-memory stores, so absolute numbers are not production numbers. Compare runs with each other. A real deployment would use separate hosts and persistent disks.
