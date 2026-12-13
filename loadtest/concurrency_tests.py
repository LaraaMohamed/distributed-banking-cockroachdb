"""Person 5: concurrent-transaction scenarios that try to expose race conditions.

    python loadtest/concurrency_tests.py --api http://localhost:8000

Each scenario states the invariant it checks. Exit code is non-zero if any scenario fails.
Results are saved to loadtest/results/concurrency-<timestamp>.json.
"""
import argparse
import json
import random
import sys
import time
import uuid
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from common import balance_of, make_account, new_client, thread_client, transfer

RESULTS = Path(__file__).parent / "results"


def run_parallel(count: int, job: Callable[[int], object], workers: int | None = None) -> list:
    """Run `job(i)` for i in range(count) so they overlap as much as possible."""
    with ThreadPoolExecutor(max_workers=workers or count) as pool:
        return list(pool.map(job, range(count)))


def attempts_of(responses: list) -> dict[str, int]:
    return dict(sorted(Counter(r.headers.get("X-Transaction-Attempts", "?") for r in responses).items()))


# ---------------------------------------------------------------- scenarios

def parallel_insertions(api: str, threads: int = 32, per_thread: int = 10) -> dict:
    """Invariant: every concurrent INSERT succeeds, ids are unique, nothing is lost."""
    probe = new_client(api)
    before = probe.get("/audit/totals").json()["account_count"]

    def job(i: int) -> list[str]:
        client = new_client(api)
        ids = []
        for n in range(per_thread):
            r = client.post("/accounts", json={"owner_name": f"par-{i}-{n}", "opening_balance": "10.00"})
            if r.status_code != 201:
                raise RuntimeError(f"insert failed: {r.status_code} {r.text}")
            ids.append(r.json()["account_id"])
        return ids

    created = [i for batch in run_parallel(threads, job) for i in batch]
    after = probe.get("/audit/totals").json()["account_count"]
    expected = threads * per_thread
    ok = len(created) == len(set(created)) == expected and after - before == expected
    return {"passed": ok, "detail": f"{len(created)} inserts, {len(set(created))} unique ids, table grew by {after - before} (expected {expected})"}


def overdraft_race(api: str, requests: int = 40) -> dict:
    """Invariant: balance 100.00, 40 concurrent debits of 10.00 -> exactly 10 succeed, balance ends at 0.00."""
    c = new_client(api)
    src, dst = make_account(c, "race-src", "100.00"), make_account(c, "race-dst", "0.00")
    responses = run_parallel(requests, lambda i: transfer(thread_client(api), src, dst, "10.00"))
    codes = Counter(r.status_code for r in responses)
    src_bal, dst_bal = balance_of(c, src), balance_of(c, dst)
    ok = codes[201] == 10 and codes[422] == requests - 10 and src_bal == 0 and dst_bal == 100 and set(codes) <= {201, 422}
    return {"passed": ok, "detail": f"status codes {dict(codes)}; src={src_bal} dst={dst_bal}; attempts {attempts_of(responses)}"}


def opposite_transfers(api: str, requests: int = 100) -> dict:
    """Invariant: A->B and B->A at the same time never deadlock or lose money."""
    c = new_client(api)
    a, b = make_account(c, "opp-a", "5000.00"), make_account(c, "opp-b", "5000.00")
    responses = run_parallel(requests, lambda i: transfer(thread_client(api), a, b, "7.00") if i % 2 == 0 else transfer(thread_client(api), b, a, "3.00"))
    codes = Counter(r.status_code for r in responses)
    forward = requests // 2
    expected_a = Decimal("5000.00") - 7 * forward + 3 * (requests - forward)
    total = balance_of(c, a) + balance_of(c, b)
    ok = set(codes) == {201} and total == Decimal("10000.00") and balance_of(c, a) == expected_a
    return {"passed": ok, "detail": f"status codes {dict(codes)}; A={balance_of(c, a)} (expected {expected_a}), total={total}; attempts {attempts_of(responses)}"}


def same_key_race(api: str, requests: int = 20) -> dict:
    """Invariant: the same Idempotency-Key sent N times at once creates exactly ONE transfer."""
    c = new_client(api)
    src, dst = make_account(c, "key-src", "100.00"), make_account(c, "key-dst", "0.00")
    key = str(uuid.uuid4())
    responses = run_parallel(requests, lambda i: transfer(thread_client(api), src, dst, "25.00", key))
    ids = {r.json().get("transfer_id") for r in responses if r.status_code == 201}
    replays = sum(r.headers.get("Idempotent-Replayed") == "true" for r in responses)
    codes = Counter(r.status_code for r in responses)
    ok = len(ids) == 1 and codes[201] == requests and replays == requests - 1 and balance_of(c, src) == 75 and balance_of(c, dst) == 25
    return {"passed": ok, "detail": f"status codes {dict(codes)}; distinct transfers {len(ids)}; replays {replays}/{requests - 1}; src={balance_of(c, src)}"}


def same_key_different_body(api: str) -> dict:
    """Invariant: reusing a key with a different request is rejected with 409 and moves no money."""
    c = new_client(api)
    src, dst = make_account(c, "kd-src", "100.00"), make_account(c, "kd-dst", "0.00")
    key = str(uuid.uuid4())
    first = transfer(c, src, dst, "10.00", key)
    second = transfer(c, src, dst, "99.00", key)
    ok = first.status_code == 201 and second.status_code == 409 and balance_of(c, src) == 90
    return {"passed": ok, "detail": f"first={first.status_code} second={second.status_code} src={balance_of(c, src)}"}


def many_to_many_conservation(api: str, accounts: int = 50, requests: int = 600, workers: int = 24) -> dict:
    """Invariant: random transfers across many accounts conserve money, balances stay >= 0, debits == credits."""
    c = new_client(api)
    ids = [make_account(c, f"mesh-{i}", "500.00") for i in range(accounts)]
    before_total = Decimal(accounts) * 500

    def job(i: int):
        src, dst = random.sample(ids, 2)
        return transfer(thread_client(api), src, dst, f"{random.randint(1, 50)}.00")

    responses = run_parallel(requests, job, workers=workers)
    codes = Counter(r.status_code for r in responses)
    balances = [balance_of(c, i) for i in ids]
    totals = c.get("/audit/totals").json()
    ok = (
        sum(balances) == before_total
        and min(balances) >= 0
        and Decimal(totals["total_debits"]) == Decimal(totals["total_credits"])
        and set(codes) <= {201, 422}
    )
    retried = sum(int(r.headers.get("X-Transaction-Attempts", "1")) > 1 for r in responses)
    return {"passed": ok, "detail": f"status codes {dict(codes)}; sum={sum(balances)} (expected {before_total}); min={min(balances)}; requests that needed a retry: {retried}; attempts {attempts_of(responses)}"}


SCENARIOS: list[tuple[str, Callable[[str], dict]]] = [
    ("parallel_insertions", parallel_insertions),
    ("overdraft_race", overdraft_race),
    ("opposite_transfers_deadlock", opposite_transfers),
    ("same_idempotency_key_race", same_key_race),
    ("same_key_different_body", same_key_different_body),
    ("many_to_many_conservation", many_to_many_conservation),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000")
    args = parser.parse_args()

    report = []
    for name, scenario in SCENARIOS:
        started = time.time()
        try:
            outcome = scenario(args.api)
        except Exception as error:  # a crash is a failure, not a pass
            outcome = {"passed": False, "detail": f"{type(error).__name__}: {error}"}
        outcome.update(name=name, seconds=round(time.time() - started, 2), invariant=(scenario.__doc__ or "").strip())
        report.append(outcome)
        print(f"[{'PASS' if outcome['passed'] else 'FAIL'}] {name} ({outcome['seconds']}s)\n       {outcome['detail']}")

    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"concurrency-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(report, indent=2))
    failed = [r["name"] for r in report if not r["passed"]]
    print(f"\n{len(report) - len(failed)}/{len(report)} scenarios passed. Saved {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
