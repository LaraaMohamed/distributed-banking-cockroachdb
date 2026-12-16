# Runtime verification evidence — 16 December 2026

This page records the latest successful automated run for the integrated banking system and the updated interactive report.

## Successful GitHub Actions run

- **Workflow:** Person 6 distribution verification
- **Run:** [#49852947063](https://github.com/LaraaMohamed/distributed-banking-cockroachdb/actions/runs/49852947063)
- **Commit:** `7da6cdf403bca127c6133b8d769cb2280398787c`
- **Result:** Success

### Verified results

| Area | Result |
|---|---|
| Automated tests | 71 passed |
| Concurrency scenarios | 6 / 6 passed |
| Three-node cluster | Started successfully; roach1, roach2 and roach3 available |
| Interactive report / Chromium | Passed |
| Load test | 3,967 requests; 132.0 req/s; 0 errors; 0.0% retries |
| Latency | p50 65.14 ms; p95 106.40 ms; p99 138.94 ms |
| SQL activity | 10,891 / 10,603 / 9,518 queries on roach1 / roach2 / roach3 |
| Node failure | roach3 stopped; 3 unique transfers committed once; 6 ledger lines; replay returned the original receipt |

### Distribution experiment

The experiment stores 2,000 UUID-keyed rows per layout and verifies the stored rows and three replicas.

| Seed | One-range baseline | Eight-range split | Change |
|---|---:|---:|---:|
| 2026 | 2,128.77 inserts/s | 2,010.44 inserts/s | -5.56% |
| 2027 | 2,104.19 inserts/s | 2,044.87 inserts/s | -2.82% |

The measurements are intentionally reported as measured. They do not show a consistent speedup from splitting on this single-machine test environment.

## Screenshots and raw logs

The successful run uploaded a GitHub Actions artifact containing the original runtime screenshots and test evidence:

**[Download the runtime evidence ZIP](https://github.com/LaraaMohamed/distributed-banking-cockroachdb/actions/runs/49852947063/artifacts/17025567438)**

Included screenshots:
- `interactive-report-overview.png` — project overview and three-node architecture.
- `person6-focused-code.png` — Person 6 focused view and source-code explanation.
- `live-dashboard.png` — live dashboard during the cluster run.

The artifact also contains the pytest output, concurrency output, load-test JSON, distribution experiment JSON, failover event log and cluster logs. These are captured by the CI workflow, not manually fabricated images.

## Dashboard reconciliation note

The captured dashboard shows all three nodes available and SQL activity across the cluster. It also displays **USD opening-balance reconciliation: CHECK** (current balance 43,300.50 versus opening 43,298.50). Debit and credit totals match. This is a separate opening-balance reconciliation warning in the test-populated snapshot and should be investigated before presenting that dashboard view as a fully clean audit.

