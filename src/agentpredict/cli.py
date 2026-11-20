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


def _cmd_sync_schedule(args: argparse.Namespace) -> int:
    from datetime import date, timedelta

    from agentpredict.fetch import Fetcher
    from agentpredict.ingest import schedule_sync
    from agentpredict.rawstore import RawStore

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    fetcher = Fetcher(conn, RawStore(settings.raw_dir), user_agent=settings.user_agent)
    max_age = timedelta(minutes=args.max_age_minutes)
    if args.page:
        report = schedule_sync.SyncReport()
        for page in args.page:
            schedule_sync.sync_event_page(
                conn, fetcher, page, today=date.today(), report=report, max_age=max_age)
    else:
        report = schedule_sync.sync_schedule(conn, fetcher, max_age=max_age)
    print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    return 0


def _cmd_sync_markets(args: argparse.Namespace) -> int:
    from datetime import timedelta

    from agentpredict.fetch import Fetcher
    from agentpredict.markets import archive
    from agentpredict.rawstore import RawStore

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    fetcher = Fetcher(conn, RawStore(settings.raw_dir), user_agent=settings.user_agent)
    report = archive.sync_polymarket(conn, fetcher,
                                     max_age=timedelta(minutes=args.max_age_minutes))
    print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    return 0


def _cmd_forecast(args: argparse.Namespace) -> int:
    from agentpredict import forecasting, ledger

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    report = forecasting.issue(conn, [forecasting.market_source], dry_run=args.dry_run)
    head = ledger.head(conn)
    print(json.dumps({**report.as_dict(), "dry_run": args.dry_run,
                      "ledger_head": head[1] if head else None}, indent=2))
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("agentpredict.web.app:create_app", factory=True, host=args.host, port=args.port,
                proxy_headers=False, server_header=False)
    return 0


def _cmd_load_odds(args: argparse.Namespace) -> int:
    from agentpredict.ingest import kaggle_odds

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    report = kaggle_odds.load(conn, args.csv)
    print(json.dumps(report.summary(), indent=2))
    if args.report:
        Path(args.report).write_text(json.dumps(
            {"summary": report.summary(), "unmatched": report.unmatched,
             "duplicate_fight": report.duplicate_fight,
             "winner_disagrees": report.winner_disagrees}, indent=2) + "\n")
        print(f"match report written to {args.report}")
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

    p = sub.add_parser(
        "sync-schedule", help="update upcoming cards and recent results from Wikipedia")
    p.add_argument("--max-age-minutes", type=int, default=60,
                   help="reuse pages fetched within this many minutes (default 60)")
    p.add_argument("--page", action="append", metavar="ARTICLE",
                   help="sync only this event article (repeatable), e.g. UFC_335")
    p.set_defaults(func=_cmd_sync_schedule)

    p = sub.add_parser("sync-markets", help="archive Polymarket UFC moneyline prices")
    p.add_argument("--max-age-minutes", type=int, default=5,
                   help="reuse a listing fetched within this many minutes (default 5)")
    p.set_defaults(func=_cmd_sync_markets)

    p = sub.add_parser(
        "forecast", help="append new or changed forecasts for upcoming bouts to the ledger")
    p.add_argument("--dry-run", action="store_true", help="show what would be issued; write nothing")
    p.set_defaults(func=_cmd_forecast)

    p = sub.add_parser("serve", help="run the website (loopback by default)")
    p.add_argument("--host", default="127.0.0.1",
                   help="address to bind (default 127.0.0.1; put a proxy in front for public use)")
    p.add_argument("--port", type=int, default=8600)
    p.set_defaults(func=_cmd_serve)

    p = sub.add_parser("load-odds", help="load historical moneylines (Kaggle ultimate-ufc CSV)")
    p.add_argument("csv", type=Path)
    p.add_argument("--report", help="write unmatched and suspect rows to this JSON file")
    p.set_defaults(func=_cmd_load_odds)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
