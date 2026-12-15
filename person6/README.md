# System integration, reliability and distribution validation

This run verifies the FastAPI application through its normal HTTP routes on a fresh local cluster. Run from the repository root with Docker Compose and Python 3.10 or newer.

## Start the cluster

On Windows, run `.\scripts\start-cluster.ps1` and `.\scripts\verify-cluster.ps1`. On Linux or macOS, run `bash scripts/start-cluster.sh` and `bash scripts/verify-cluster.sh`. Then start the API and confirm that it responds at [localhost:8000/health](http://localhost:8000/health).

```sh
docker compose -f docker-compose.yml -f docker-compose.api.yml up -d --build api
```

Capture the initial three-node view in the [HAProxy stats page](http://localhost:8404). Confirm that all three backends are healthy before starting.

## Run the live demo

```sh
python person6/verify_failover.py --node roach3 --stop-node --evidence person6-run.jsonl
```

Use a fresh evidence filename for each run. The command stops the named CockroachDB container and leaves it stopped for inspection. The default local configuration uses in-memory node stores, so use a disposable cluster and stop only one node. Restarting the stopped container may register a new node ID. Leave both surviving nodes running until you finish capturing the evidence.

| Check | Evidence |
| --- | --- |
| Healthy baseline | `containers_before`, `health_before`, and a baseline HTTP 201 |
| Shutdown overlaps traffic | `stop_requested` and the separately logged `shutdown_overlap` request |
| New write during the outage | `containers_during_outage` shows the target stopped, followed by a new HTTP 201 in `confirmed_outage` |
| Safe application replay | `outage_replay` returns the same transfer ID with the replay header set to true |
| Consistent database | `audit_pass` records three unique transfers, six transfer ledger lines, exact balances of 96.25 and 103.75 USD, and 200.00 USD total |
| Failed scenario | `verification_failed` records the reason and the process exits with code 1 |

Capture the HAProxy stats page again when the target backend is marked down. Keep the stopped node visible in `docker compose ps -a` beside the terminal output that shows `confirmed_outage` and `audit_pass`. For the report, attach those screenshots and the JSONL log, and cite the exact run date, stopped node, and outage transfer ID.

## Historical live evidence (pre-merge revision)

The [evidence folder](evidence/) contains the live process-based run. It used the repository schema, CockroachDB v23.1.30, HAProxy 2.8.15 and the FastAPI app. The test environment ran the services on loopback with in-memory stores and used process state and a termination signal in place of Docker inspection and stop commands. The Docker command above remains the reproduction path on a machine with Compose.

The [university submission checklist](Submission_Checklist.md) maps the assignment requirements to the repository and the test evidence.

The repository's [original final report](../docs/Final_Report.pdf) and [reliability results](../docs/reliability.md) document the team's earlier run. The [interactive report](Banking_Transfer_Interactive_Report.html) explains the six project roles and walks through the recorded integration checks. Download the HTML and open it in a browser.

## Distribution experiment and integrated revision

The integration branch combines the reliability fixes from main with the Person 6 verifier, distribution lab and evidence. See [experiment guide](DISTRIBUTION_LAB.md) for commands and the measured results. The [merged verification workflow](https://github.com/LaraaMohamed/distributed-banking-cockroachdb/actions/runs/49487705425) is the source for current verification status. Historical evidence was recorded before the merge and is not a substitute for testing the combined revision.
