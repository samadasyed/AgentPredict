#!/usr/bin/env python3
"""Check a downloaded copy of the AgentPredict forecast ledger. Standard library only.

    python3 verify_ledger.py ledger.jsonl [--expect HASH ...] [--checkpoints checkpoints.jsonl]

Every entry's hash is recomputed from its content and the hash before it:

    entry_hash = SHA-256( prev_hash + "\\n" + canonical_json(entry) )

where canonical_json is the entry's detail, fight_id, forecaster, issued_at and
prob_a (a string with six decimals) as JSON with sorted keys, no spaces and
ASCII escapes, and the first entry's prev_hash is 64 zeros. Changing, removing
or reordering any entry changes every hash after it.

--expect takes a head you saved earlier (from the scoreboard page or the
project's checkpoints file) and requires it to be in the chain: that is what
proves old forecasts were not rewritten after you looked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys

GENESIS = "0" * 64


def entry_hash(prev_hash: str, entry: dict) -> str:
    payload = json.dumps(
        {"detail": entry["detail"], "fight_id": entry["fight_id"],
         "forecaster": entry["forecaster"], "issued_at": entry["issued_at"],
         "prob_a": entry["prob_a"]},
        sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(f"{prev_hash}\n{payload}".encode()).hexdigest()


def verify(lines, expected=()) -> tuple[int, str]:
    """Returns (entries, head). Raises ValueError at the first problem."""
    prev, issued, count, seen = GENESIS, "", 0, set()
    for number, raw in enumerate(lines, start=1):
        if not raw.strip():
            continue
        entry = json.loads(raw)
        if entry["prev_hash"] != prev:
            raise ValueError(f"line {number}: does not follow the entry before it")
        if entry_hash(prev, entry) != entry["entry_hash"]:
            raise ValueError(f"line {number}: content does not match its hash")
        if entry["issued_at"] < issued:
            raise ValueError(f"line {number}: issued before the entry before it")
        prev, issued, count = entry["entry_hash"], entry["issued_at"], count + 1
        seen.add(prev)
    missing = [h for h in expected if h not in seen]
    if missing:
        raise ValueError(f"published head not in this ledger: {missing[0]}")
    return count, prev


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("ledger", help="ledger.jsonl as downloaded")
    parser.add_argument("--expect", action="append", default=[], metavar="HASH",
                        help="a head published earlier that must be in the chain (repeatable)")
    parser.add_argument("--checkpoints", metavar="FILE",
                        help="a checkpoints.jsonl file: every head in it must be in the chain")
    args = parser.parse_args(argv)
    expected = list(args.expect)
    if args.checkpoints:
        with open(args.checkpoints, encoding="utf-8") as handle:
            expected += [json.loads(line)["entry_hash"] for line in handle if line.strip()]
    try:
        with open(args.ledger, encoding="utf-8") as handle:
            count, head = verify(handle, expected)
    except (ValueError, KeyError, json.JSONDecodeError) as problem:
        print(f"FAILED: {problem}", file=sys.stderr)
        return 1
    print(f"ok: {count} entries, {len(expected)} published head(s) found, head {head}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
