"""Person 5: offline tests for the load-test helpers (metric parsing, percentiles)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "loadtest"))

from common import latency_summary, parse_haproxy_csv, parse_prometheus, percentile  # noqa: E402

PROM = """# HELP sql_query_count Number of SQL queries
# TYPE sql_query_count counter
sql_query_count 1500
sql_conns 12
sys_cpu_combined_percent_normalized 0.25
sql_txn_contended_count{node="1"} 3
sql_txn_contended_count{node="2"} 4
unrelated_metric 99
"""

HAPROXY = """# pxname,svname,qcur,qmax,scur,smax,slim,stot,status
cockroach_sql,FRONTEND,,,0,0,4096,0,OPEN
cockroach_sql,roach1,0,0,3,5,,120,UP
cockroach_sql,roach2,0,0,2,4,,100,UP
cockroach_sql,roach3,0,0,0,0,,0,DOWN
cockroach_sql,BACKEND,0,0,5,9,,220,UP
stats,FRONTEND,,,0,0,4096,0,OPEN
"""


def test_percentile_nearest_rank() -> None:
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == 50.0
    assert percentile(values, 95) == 95.0
    assert percentile(values, 99) == 99.0
    assert percentile([], 99) == 0.0


def test_latency_summary_fields() -> None:
    summary = latency_summary([10.0, 20.0, 30.0, 40.0])
    assert summary["count"] == 4
    assert summary["max_ms"] == 40.0
    assert summary["p50_ms"] == 20.0


def test_parse_prometheus_sums_labelled_series_and_ignores_others() -> None:
    parsed = parse_prometheus(PROM)
    assert parsed["sql_query_count"] == 1500
    assert parsed["sql_conns"] == 12
    assert parsed["sql_txn_contended_count"] == 7
    assert "unrelated_metric" not in parsed


def test_parse_haproxy_csv_only_returns_sql_servers() -> None:
    parsed = parse_haproxy_csv(HAPROXY)
    assert set(parsed) == {"roach1", "roach2", "roach3"}
    assert parsed["roach1"]["sessions_total"] == 120
    assert parsed["roach3"]["status"] == "DOWN"
