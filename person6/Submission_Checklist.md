# University submission checklist

This checklist uses the Distributed Database Systems assignment text provided for the project.

| University requirement | Where to verify it |
| --- | --- |
| Team of 4–6 members and one topic | Confirm the roster on the submission form. The repository implements the banking transfer topic. |
| Schema designed for a distributed database | [SQL schema](../schema/01_init.sql), [ERD](../docs/erd.md), and [design decisions](../docs/design-decisions.md), and [range distribution experiment](DISTRIBUTION_LAB.md) |
| CockroachDB v23.1 with 2–4 nodes and a CLI or REST API | [Three-node Compose configuration](../docker-compose.yml), [cluster setup](../docs/cluster-setup.md), and [REST API instructions](../docs/backend.md) |
| Failed transaction handling, serialization retries, idempotent sends, and connection failover | [Backend](../docs/backend.md), [reliability](../docs/reliability.md), and [integration evidence](evidence/README.md) |
| Load test and evidence that all nodes are utilized | [Load-testing methodology and team results](../docs/load-testing.md) and the supplementary [live test evidence](evidence/) |
| Stop a node while the app is running and demonstrate continued operation | [Demo procedure](README.md) and [integration evidence](evidence/README.md) |
| Attempt multiple simultaneous insertions | The parallel-insertions scenario in [concurrency tests](../loadtest/concurrency_tests.py), with results in the [live evidence](evidence/) |
| GitHub repo with code and documentation | [Team repository](https://github.com/ZyadWKhedr/distributed-banking-cockroachdb). The integrated fork contains the `person6/` folder; team main submission is a separate step. |
| PDF report documenting the process | [Existing team report](../docs/Final_Report.pdf). [Updated unified report](../docs/Final_Report_Updated.pdf) covers all six roles and the integrated evidence. |
| Submit the team roster and code by December 21 | Confirm the form link and required fields with the team. The supplied assignment excerpt did not include the link. |

For the final upload, confirm that the instructors can open the GitHub link, render the ERD in the repository or PDF, and access the outage evidence from the submitted revision.
