
# Distributed Banking Transfer System (CockroachDB v23.1)

**Course:** Distributed Database Systems — Fall 2026  
**Institution:** Faculty of Computers and Data Sciences, Alexandria University  
**Stack:** CockroachDB v23.1 (`cockroachdb/cockroach:v23.1.30`), HAProxy 2.8, Python 3.12 / FastAPI, Psycopg 3 (`CrdbConnection`), `psycopg_pool`, Docker Compose

A fault-tolerant distributed banking transfer system built on a **3-node CockroachDB v23.1 cluster** behind **HAProxy**, paired with a **FastAPI** REST API that enforces **SERIALIZABLE** transactions, **automatic transaction retries** (`40001`, `40P01`, `40003`, connection drops), **idempotent transfers** (`Idempotency-Key`), **double-entry ledger accounting**, and **connection-pool self-healing & failover**.

---

## Architecture Overview

```mermaid
flowchart LR
    Client["Client / Load Tester (HTTP)"] --> API["FastAPI Banking API (:8000)"]
    API -->|"psycopg_pool (check_connection, keepalives)"| HAProxy["HAProxy (:26257, stats :8404)"]
    API -.->|"DATABASE_FALLBACK_HOSTS (if HAProxy down)"| R1
    HAProxy -->|"leastconn + GET /health?ready=1"| R1["roach1 (:26257 / :8081)"]
    HAProxy -->|"leastconn + GET /health?ready=1"| R2["roach2 (:26257 / :8082)"]
    HAProxy -->|"leastconn + GET /health?ready=1"| R3["roach3 (:26257 / :8083)"]
    R1 <-->|"Raft Consensus (num_replicas=3)"| R2
    R2 <-->|"Raft Consensus (num_replicas=3)"| R3
    R1 <-->|"Raft Consensus (num_replicas=3)"| R3
```

---

## Project Phases & Documentation

| Phase / Role | Scope | Key Files & Docs |
| :--- | :--- | :--- |
| **1 — Database Design & Distribution** | Schema, constraints, indexes, ERD, UUID range distribution, 3-node Raft quorum rationale | [schema/01_init.sql](schema/01_init.sql), [docs/erd.md](docs/erd.md), [docs/design-decisions.md](docs/design-decisions.md) |
| **2 — Cluster & Infrastructure** | 3-node CockroachDB v23.1.30 Compose cluster, one-shot `init` job (`num_replicas=3`), HAProxy 2.8 TCP load balancing & health checks | [docker-compose.yml](docker-compose.yml), [haproxy/haproxy.cfg](haproxy/haproxy.cfg), [scripts/](scripts/), [docs/cluster-setup.md](docs/cluster-setup.md) |
| **3 — Backend & Transaction Gateway** | FastAPI REST API, double-entry ledger transfers, `SERIALIZABLE` retries with exponential backoff + jitter, unit & integration tests | [app/](app/), [tests/](tests/), [Dockerfile](Dockerfile), [docker-compose.api.yml](docker-compose.api.yml), [docs/backend.md](docs/backend.md) |
| **4 — Reliability & Fault Tolerance** | `check_connection`, `max_lifetime`, TCP keepalives, `DATABASE_FALLBACK_HOSTS`, `/health/pool`, client retry & recovery audit scripts | [app/database.py](app/database.py), [app/settings.py](app/settings.py), [tools/idempotent_client.py](tools/idempotent_client.py), [tools/recovery_test.py](tools/recovery_test.py), [docs/reliability.md](docs/reliability.md) |
| **5 — Concurrency & Load Testing** | 6 race-condition scenarios, closed-loop worker sweep, per-node SQL/HAProxy/CPU utilisation monitoring | [loadtest/concurrency_tests.py](loadtest/concurrency_tests.py), [loadtest/load_test.py](loadtest/load_test.py), [docs/load-testing.md](docs/load-testing.md) |
| **6 — Integration, Reports & Docs** | Unified documentation, final project report PDF, and beginner explanatory study guide PDF | [README.md](README.md), [docs/Final_Report.pdf](docs/Final_Report.pdf), [docs/Project_Study_Guide_and_Glossary.pdf](docs/Project_Study_Guide_and_Glossary.pdf) |

---

## Repository Layout

```text
├── app/                        # FastAPI service, transaction retry gateway, pool, schemas
├── docs/                       # Architecture diagrams, ERD, phase docs, and PDF reports
├── haproxy/                    # HAProxy TCP load balancer & health check config
├── loadtest/                   # Concurrency race tests and closed-loop load test suite
├── schema/                     # CockroachDB SQL DDL (banking_db)
├── scripts/                    # Cluster start, init, verify, failover, and reset scripts (.ps1/.sh)
├── tests/                      # Unit tests (offline) and live cluster/API integration tests
├── tools/                      # Idempotent client demo and live node-failure recovery test
├── Dockerfile                  # Container image for the Banking API
├── docker-compose.yml          # 3 CockroachDB nodes + init job + HAProxy
├── docker-compose.api.yml      # Banking API container joined to crdb-net
├── requirements.txt            # Runtime Python dependencies
└── requirements-dev.txt        # Runtime + pytest and httpx for testing
```

---

## Quick Start

### 1. Start the 3-Node CockroachDB Cluster + HAProxy

From the project root:

**Windows (PowerShell):**
```powershell
.\scripts\start-cluster.ps1
.\scripts\verify-cluster.ps1
```

**Linux / macOS:**
```bash
./scripts/start-cluster.sh
./scripts/verify-cluster.sh
```

This starts `roach1`, `roach2`, `roach3` (DB Consoles on ports `8081`, `8082`, `8083`), runs the one-shot `crdb-init` container to apply `schema/01_init.sql` and set `num_replicas = 3`, and exposes HAProxy SQL on `localhost:26257` (stats UI at `http://localhost:8404`).

### 2. Start the Banking API

**Option A — In Docker on `crdb-net`:**
```bash
docker compose -f docker-compose.yml -f docker-compose.api.yml up -d --build api
```

**Option B — Locally in a Python virtual environment:**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --port 8000
```

Interactive Swagger docs are available at `http://localhost:8000/docs`.

---

## API Endpoints

| Method | Path | Purpose | Status |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Database round-trip returning serving `gateway_node` and version | `200` |
| `GET` | `/health/pool` | Live `psycopg_pool` counters (`pool_size`, `pool_available`, `requests_waiting`, `connections_lost`) | `200` |
| `POST` | `/accounts` | Create an account with currency and opening balance | `201` |
| `GET` | `/accounts` | Keyset-paginated account list (`limit`, `after`, `status`) | `200` |
| `GET` | `/accounts/{account_id}` | Fetch one account | `200` |
| `PATCH` | `/accounts/{account_id}` | Update account status (`ACTIVE`, `FROZEN`, `CLOSED`) | `200` |
| `GET` | `/accounts/{account_id}/transfers` | Transfer history for an account | `200` |
| `GET` | `/accounts/{account_id}/ledger` | Double-entry ledger lines for an account | `200` |
| `POST` | `/transfers` | Execute atomic transfer (requires `Idempotency-Key: <uuid>`) | `201` |
| `GET` | `/transfers/{transfer_id}` | Fetch transfer receipt and `DEBIT`/`CREDIT` entries | `200` |
| `GET` | `/audit/totals` | System-wide account count, total balance, transfer count, debits, and credits | `200` |

---

## Running Tests & Stress Suites

### Unit & Integration Tests (`pytest`)
```bash
pytest
```
- **Offline tests** (`tests/test_retry.py`, `tests/test_validation.py`, `tests/test_reliability.py`, `tests/test_loadtest_helpers.py`): 37 tests covering retry decisions, backoff jitter, validation/fingerprinting, connection-pool self-healing, fallback host strings, and metric parsers (no cluster required).
- **Cluster/API tests** (`tests/test_database_flow.py`, `tests/test_api.py`): real `SERIALIZABLE` race tests, rollbacks, idempotent replay, 48 parallel inserts, and full HTTP endpoint coverage (automatically skipped if the cluster is not reachable).

### Concurrency & Load Tests
```bash
python loadtest/concurrency_tests.py --api http://localhost:8000
python loadtest/load_test.py --api http://localhost:8000 --sweep 4,8,16,32 --duration 30
python loadtest/load_test.py --api http://localhost:8000 --workers 16 --duration 30 --accounts 5
```

### Idempotency & Live Node-Failure Recovery Demos
```bash
python tools/idempotent_client.py --api http://localhost:8000 --sends 5

# Terminal 1:
python tools/recovery_test.py --api http://localhost:8000 --seconds 90
# Terminal 2 (~20s in):
docker stop roach3
```

---

## Measured Results Summary

- **Offline Test Suite:** 37 / 37 tests passed (`pytest` on `test_retry.py`, `test_validation.py`, `test_reliability.py`, `test_loadtest_helpers.py`).
- **Concurrency Scenarios ([docs/load-testing.md](docs/load-testing.md)):** 6 / 6 passed (`parallel_insertions` 320 unique inserts, `overdraft_race` 10/40 succeeded with balance `0.00`, `opposite_transfers_deadlock` 100/100 succeeded, `same_idempotency_key_race` 1 transfer + 19 replays, `same_key_different_body` `409`, `many_to_many_conservation` 600 transfers conserving `25000.00`).
- **Load Sweep (`--sweep 4,8,16,32 --duration 30`, 200 accounts):** Peaked at **86.0 req/s** at 8 workers (p50 `84.13 ms`, p95 `183.22 ms`, p99 `259.86 ms`, `0.0%` errors), with balanced SQL query counts across all 3 CockroachDB nodes (`6271 / 7028 / 6918` at 8 workers). Under extreme hot-row contention (`--accounts 5`, 16 workers), `31.09%` of transfers triggered automatic `40001` retries while preserving `debits == credits`.
- **Node-Failure Recovery ([docs/reliability.md](docs/reliability.md)):** Stopping `roach3` mid-run during a 90-second test (`tools/recovery_test.py`) yielded **8,567 / 8,567** committed transfers, **0** failed consistency checks, `20000.00 -> 20000.00` total balance conservation, and `debits == credits`.

---

## Reports & Study Materials

- **[Final Project Report (PDF)](docs/Final_Report.pdf)** — Complete technical report covering requirements, schema & ERD, cluster topology, transaction retries, fault tolerance, concurrency/load benchmarks, and stress-test verification.
- **[Explanatory Study Guide & Glossary (PDF)](docs/Project_Study_Guide_and_Glossary.pdf)** — Step-by-step beginner walkthrough of every phase, all distributed-database concepts (CockroachDB, Raft, Quorum, Leaseholders, HAProxy, SERIALIZABLE, Idempotency), every abbreviation/error code, and viva Q&A preparation.

## Security, persistence and failover

- TLS and API key: `docs/security.md`
- Keep data on disk: set `CRDB_STORE=/cockroach/cockroach-data`
- Failover against the leaseholder: `scripts/failover-leaseholder.sh`
- Expired idempotency keys: `python tools/purge_expired_keys.py`
