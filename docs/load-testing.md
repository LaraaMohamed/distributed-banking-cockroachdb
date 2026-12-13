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

## 3. Results (fill in from your own run)

Do not copy numbers from anywhere else: run the commands on your machine and paste the generated `loadtest/results/*.md` here.

| Workers | Requests | Throughput (req/s) | p50 ms | p95 ms | p99 ms | Error % | Transfers retried % |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | | | | | | | |
| 8 | | | | | | | |
| 16 | | | | | | | |
| 32 | | | | | | | |

Questions to answer in the analysis:

1. Where does throughput stop growing as workers increase, and what happens to p95/p99 after that point?
2. How does the retry percentage change with `--accounts 200` vs `--accounts 5`? (hot-row contention)
3. Are the HAProxy sessions and SQL query counts spread across all three nodes?
4. Did any scenario in `concurrency_tests.py` fail? If so, which invariant?
5. Test environment caveat: the cluster runs on one machine with in-memory stores, so absolute numbers are not production numbers; compare runs against each other.
