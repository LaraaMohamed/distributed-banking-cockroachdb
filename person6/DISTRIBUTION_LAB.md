# Person 6 — distributed data layout experiment

Run from the repo root with the existing three-node local cluster and Python dependencies installed.

Read-only inspection of the banking tables:

    python person6/distribution_lab.py --evidence person6/evidence/layout.json

Controlled, isolated UUID insert experiment (does not change the banking schema):

    python person6/distribution_lab.py --benchmark --cleanup --rows 2000 --workers 8 --seed 2026 --evidence person6/evidence/layout-2026.json
    python person6/distribution_lab.py --benchmark --cleanup --rows 2000 --workers 8 --seed 2027 --evidence person6/evidence/layout-2027.json

Offline helper tests:

    python -m unittest discover -s person6 -p 'test_distribution_lab.py'

The experiment compares default automatic splitting against seven manual UUID
split points plus SCATTER, with the same insert count, UUIDs and concurrency.
JSON includes actual range IDs, replica membership, leaseholders, insert
throughput, p50/p95/p99 latency, errors and verified row counts. The workload
uses isolated synthetic tables, not the live banking transactions. SCATTER is
best effort; actual lease placement may be uneven. Repeat experiments and
compare observed distributions; do not claim speedup or balanced leases unless
the measured evidence supports it. Use a disposable local cluster. Without
--cleanup, the uniquely named experiment database is retained for inspection.

SQL syntax: https://www.cockroachlabs.com/docs/v23.1/show-ranges

No live results are included until the experiment is actually run.
