"""Person 4: offline tests for pooling, failover configuration and connection recovery."""
from contextlib import contextmanager
from dataclasses import replace
from typing import Any

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict
from psycopg_pool import ConnectionPool

from app.database import build_conninfo, build_pool, pool_snapshot
from app.errors import TransactionAbandoned
from app.retry import BackoffPlan, TransactionGateway
from app.settings import load_knobs


def test_conninfo_without_fallback_keeps_single_host() -> None:
    knobs = replace(load_knobs(), database_url="postgresql://root@haproxy:26257/banking_db?sslmode=disable")
    info = conninfo_to_dict(build_conninfo(knobs))
    assert info["host"] == "haproxy"
    assert info["dbname"] == "banking_db"


def test_conninfo_with_fallback_lists_hosts_in_order() -> None:
    knobs = replace(
        load_knobs(),
        database_url="postgresql://root@haproxy:26257/banking_db?sslmode=disable",
        fallback_hosts=("roach1:26257", "roach2", "roach3:26259"),
    )
    info = conninfo_to_dict(build_conninfo(knobs))
    assert info["host"] == "haproxy,roach1,roach2,roach3"
    # a fallback without a port inherits the primary port
    assert info["port"] == "26257,26257,26257,26259"
    assert info["sslmode"] == "disable"


def test_pool_is_configured_for_self_healing() -> None:
    knobs = replace(load_knobs(), pool_floor=1, pool_ceiling=4, pool_max_lifetime_seconds=60.0)
    pool = build_pool(knobs)
    try:
        assert isinstance(pool, ConnectionPool)
        assert pool._check is ConnectionPool.check_connection
        assert pool.max_lifetime == 60.0
        assert pool.reconnect_timeout == knobs.pool_reconnect_timeout_seconds
        assert pool.kwargs["connect_timeout"] == knobs.connect_timeout_seconds
        assert pool.kwargs["autocommit"] is True
    finally:
        pool.close()


def test_pool_snapshot_reports_known_counters() -> None:
    class FakePool:
        def get_stats(self) -> dict[str, int]:
            return {"pool_size": 3, "pool_available": 2, "connections_lost": 1, "unrelated": 9}

    snap = pool_snapshot(FakePool())  # type: ignore[arg-type]
    assert snap["pool_size"] == 3
    assert snap["pool_available"] == 2
    assert snap["connections_lost"] == 1
    assert snap["requests_waiting"] == 0
    assert "unrelated" not in snap


class FlakyLink:
    def __init__(self, fail_with: Exception | None) -> None:
        self.fail_with = fail_with

    @contextmanager
    def transaction(self):  # type: ignore[no-untyped-def]
        yield self


class FlakyPool:
    """A pool whose first N checkouts fail the way a dead node / dead socket does."""

    def __init__(self, checkout_failures: int) -> None:
        self.checkout_failures = checkout_failures
        self.checkouts = 0

    @contextmanager
    def connection(self):  # type: ignore[no-untyped-def]
        self.checkouts += 1
        if self.checkouts <= self.checkout_failures:
            raise psycopg.OperationalError("server closed the connection unexpectedly")
        yield FlakyLink(None)


def _gateway(pool: Any, attempts: int = 5) -> TransactionGateway:
    return TransactionGateway(pool, BackoffPlan(attempts, 0.0, 0.0), napper=lambda _s: None)


def test_gateway_recovers_when_first_connections_are_dead() -> None:
    pool = FlakyPool(checkout_failures=2)
    settled = _gateway(pool).run(lambda link: "done", replay_safe=False)
    assert settled.value == "done"
    assert settled.attempts == 3  # two dead connections, third one works


def test_gateway_gives_up_with_503_when_every_connection_is_dead() -> None:
    pool = FlakyPool(checkout_failures=99)
    with pytest.raises(TransactionAbandoned):
        _gateway(pool, attempts=3).run(lambda link: "done", replay_safe=True)
    assert pool.checkouts == 3
