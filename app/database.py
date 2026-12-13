"""Connection pool for CockroachDB (Psycopg 3 + psycopg_pool).

Reliability layers, from the outside in:

1. HAProxy health-checks the nodes and only routes new connections to live ones
   (see haproxy/haproxy.cfg). This is the primary failover mechanism.
2. libpq multi-host failover: if DATABASE_FALLBACK_HOSTS is set, those hosts are
   appended to the connection string, so a *new* connection still succeeds even if
   HAProxy itself is down (it tries the next host in the list).
3. The pool validates every connection on checkout (`check_connection`), discards
   broken ones, and replaces them in the background (`reconnect_timeout`).
4. TransactionGateway (retry.py) re-runs a whole transaction on a fresh connection
   when a connection dies mid-transaction.
"""
import logging
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.crdb import CrdbConnection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .settings import RuntimeKnobs

log = logging.getLogger("banking.pool")


def build_conninfo(knobs: RuntimeKnobs) -> str:
    """Return a libpq connection string that lists the primary host plus any fallbacks.

    libpq accepts comma-separated `host` and `port` lists and tries them in order.
    """
    parts = conninfo_to_dict(knobs.database_url)
    if not knobs.fallback_hosts:
        return make_conninfo(knobs.database_url)

    default_port = str(parts.get("port") or "26257")
    hosts = [str(parts.get("host") or "localhost")]
    ports = [default_port]
    for entry in knobs.fallback_hosts:
        host, _, port = entry.partition(":")
        hosts.append(host)
        ports.append(port or default_port)
    return make_conninfo(knobs.database_url, host=",".join(hosts), port=",".join(ports))


def _log_reconnect_failure(failed_pool: ConnectionPool) -> None:
    log.error("pool %s gave up reconnecting to the database", failed_pool.name)


def build_pool(knobs: RuntimeKnobs) -> ConnectionPool:
    connect_kwargs: dict[str, Any] = {
        "autocommit": True,
        "row_factory": dict_row,
        "application_name": knobs.application_label,
        # Do not hang on a dead node: fail fast so the retry loop can pick another one.
        "connect_timeout": knobs.connect_timeout_seconds,
        # Detect half-open TCP connections (node killed without a FIN) in ~45 s at most.
        "keepalives": 1,
        "keepalives_idle": 15,
        "keepalives_interval": 10,
        "keepalives_count": 3,
    }
    return ConnectionPool(
        conninfo=build_conninfo(knobs),
        connection_class=CrdbConnection,
        min_size=knobs.pool_floor,
        max_size=knobs.pool_ceiling,
        timeout=knobs.pool_wait_seconds,
        name=knobs.application_label,
        kwargs=connect_kwargs,
        # Run `SELECT 1` on checkout; broken connections are dropped, not handed to callers.
        check=ConnectionPool.check_connection,
        # Recycle connections so they re-balance across nodes after a node comes back.
        max_lifetime=knobs.pool_max_lifetime_seconds,
        max_idle=knobs.pool_max_idle_seconds,
        reconnect_timeout=knobs.pool_reconnect_timeout_seconds,
        reconnect_failed=_log_reconnect_failure,
        open=False,
    )


def pool_snapshot(pool: ConnectionPool) -> dict[str, int]:
    """Current pool statistics (used by /health/pool and the load tests)."""
    stats = pool.get_stats()
    keys = (
        "pool_min",
        "pool_max",
        "pool_size",
        "pool_available",
        "requests_waiting",
        "requests_num",
        "requests_errors",
        "requests_timeouts",
        "connections_num",
        "connections_errors",
        "connections_lost",
    )
    return {key: int(stats.get(key, 0)) for key in keys}


__all__ = ["build_conninfo", "build_pool", "pool_snapshot", "psycopg"]
