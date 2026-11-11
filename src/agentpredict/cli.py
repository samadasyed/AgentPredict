"""Command-line entry point: ``ap <command>``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from agentpredict import db
from agentpredict.config import load_settings


def _cmd_migrate(args: argparse.Namespace) -> int:
    settings = load_settings()
    conn = db.connect(settings.db_path)
    applied = db.migrate(conn)
    from agentpredict.ingest.identity import backfill_name_keys

    with conn:
        backfill_name_keys(conn)
    print(f"{settings.db_path}: " + (f"applied {', '.join(applied)}" if applied else "up to date"))
    return 0


def _cmd_ingest_csv(args: argparse.Namespace) -> int:
    from agentpredict.ingest import load, ufcstats_csv

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    dataset = ufcstats_csv.read(args.directory)
    with conn:
        for fighter in dataset.fighters:
            load.upsert_fighter(conn, fighter)
        for event in dataset.events:
            load.upsert_event(conn, event)
        # Oldest first, so a fighter's slug and id order follow their debut.
        for fight in reversed(dataset.fights):
            load.upsert_fight(conn, fight)
    counts = {
        table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in ("fighters", "events", "fights", "fight_round_stats")
    }
    print(json.dumps({"loaded": counts, "issues": dataset.issues.summary()}, indent=2))
    if args.issues:
        Path(args.issues).write_text(json.dumps(dataset.issues.__dict__, indent=2) + "\n")
        print(f"issue details written to {args.issues}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ap", description="AgentPredict MMA operations")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("migrate", help="apply pending database migrations").set_defaults(
        func=_cmd_migrate)

    p = sub.add_parser("ingest-csv", help="load a UFCStats-layout CSV dump (bootstrap)")
    p.add_argument("directory", type=Path)
    p.add_argument("--issues", help="write the full list of data issues to this JSON file")
    p.set_defaults(func=_cmd_ingest_csv)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
