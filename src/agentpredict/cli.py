"""Command-line entry point: ``ap <command>``."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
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


def _cmd_sync_stats(args: argparse.Namespace) -> int:
    from datetime import timedelta

    from agentpredict.fetch import Fetcher
    from agentpredict.ingest import stats_sync
    from agentpredict.rawstore import RawStore

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    fetcher = Fetcher(conn, RawStore(settings.raw_dir), user_agent=settings.user_agent)
    report = stats_sync.sync_stats(conn, fetcher,
                                   max_age=timedelta(minutes=args.max_age_minutes))
    print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    return 0


def _cmd_sync_prices(args: argparse.Namespace) -> int:
    from agentpredict.fetch import Fetcher
    from agentpredict.markets import history
    from agentpredict.rawstore import RawStore

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    if args.near_card_only and not history.card_is_near(conn):
        print(json.dumps({"skipped": "no card within a day"}))
        return 0
    fetcher = Fetcher(conn, RawStore(settings.raw_dir), user_agent=settings.user_agent)
    report = history.sync_price_history(conn, fetcher)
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
    sources, notes = [], []
    try:
        sources.append(forecasting.model_source())
    except (FileNotFoundError, ImportError) as exc:
        notes.append(f"model forecasts skipped: {exc}")
    sources.append(forecasting.market_source)
    report = forecasting.issue(conn, sources, dry_run=args.dry_run)
    if args.checkpoint and not args.dry_run:
        line = forecasting.publish_checkpoint(conn, args.checkpoint)
        notes.append(f"checkpoint appended to {args.checkpoint}" if line
                     else "checkpoint unchanged")
    head = ledger.head(conn)
    print(json.dumps({**report.as_dict(), "notes": notes, "dry_run": args.dry_run,
                      "ledger_head": head[1] if head else None}, indent=2))
    return 0


def _cmd_grade(args: argparse.Namespace) -> int:
    from agentpredict import grading

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    report = grading.grade_due(conn)
    print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    return 0


def _cmd_analyze(args: argparse.Namespace) -> int:
    from agentpredict.analysis import job
    from agentpredict.analysis.ollama import OllamaWriter

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    writer = OllamaWriter(settings.ollama_url, settings.analysis_model)
    report = job.run(conn, writer, limit=args.limit)
    print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    return 0


def _cmd_verify_ledger(args: argparse.Namespace) -> int:
    from agentpredict import backup, ledger

    settings = load_settings()
    conn = db.connect(settings.db_path, read_only=True)
    try:
        entries = ledger.verify(conn)
        checkpoints = backup.verify_checkpoints(conn, args.checkpoints) if args.checkpoints else 0
    except ledger.LedgerError as exc:
        print(f"LEDGER CHECK FAILED: {exc}", file=sys.stderr)
        return 1
    head = ledger.head(conn)
    print(json.dumps({"entries": entries, "checkpoints_matched": checkpoints,
                      "ledger_head": head[1] if head else None}, indent=2))
    return 0


def _cmd_backup(args: argparse.Namespace) -> int:
    from agentpredict import backup

    settings = load_settings()
    dest = args.dir or settings.data_dir / "backups"
    path = backup.snapshot(settings.db_path, dest)
    removed = backup.prune(dest, keep=args.keep)
    print(json.dumps({"snapshot": str(path), "bytes": path.stat().st_size,
                      "removed": [p.name for p in removed]}, indent=2))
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


def _cmd_rate(args: argparse.Namespace) -> int:
    from agentpredict.ratings import store

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    as_of = date.fromisoformat(args.as_of) if args.as_of else None
    print(json.dumps(store.rebuild(conn, as_of=as_of), indent=2))
    return 0


_MIN_EVENTS_FOR_INTERVALS = 10


def _cmd_backtest(args: argparse.Namespace) -> int:
    from agentpredict.evaluation import report
    from agentpredict.ingest import kaggle_odds
    from agentpredict.modeling import backtest, features, lineup
    from agentpredict.modeling.dataset import load_bouts

    settings = load_settings()
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    bouts = load_bouts(conn)
    table = features.build_feature_table(
        bouts, features.load_fighter_attributes(conn), features.load_fight_stats(conn))
    folds = backtest.make_folds(lineup.FIRST_FOLD, bouts[-1].day, months=lineup.REFIT_MONTHS)
    forecasts = backtest.walk_forward(table, lineup.headline_models(), folds,
                                      blends=lineup.HEADLINE_BLENDS)
    market = kaggle_odds.market_probabilities(conn)
    written = backtest.store_forecasts(conn, forecasts, lineup.STORED_MODELS, market=market)
    print(f"{written} rows written to backtest_forecasts ({len(folds)} folds, "
          f"the last one fitted on bouts before {folds[-1].start})")

    frame = report.scored_frame(forecasts, market)
    names = [*lineup.STORED_MODELS, "market"]
    day = frame["day"]
    for label, part in (
        (f"{lineup.SCORE_FROM} to {lineup.BLIND_FROM} (development window)",
         frame[(day >= str(lineup.SCORE_FROM)) & (day < str(lineup.BLIND_FROM))]),
        (f"{lineup.BLIND_FROM} to {lineup.BLIND_THROUGH} (blind test)",
         frame[(day >= str(lineup.BLIND_FROM)) & (day <= str(lineup.BLIND_THROUGH))]),
        (f"after {lineup.BLIND_THROUGH} (since the blind test)",
         frame[day > str(lineup.BLIND_THROUGH)]),
    ):
        if part.empty:
            continue
        events = part["event_id"].nunique()
        # An interval resampled from a handful of events is not worth printing.
        enough = events >= _MIN_EVENTS_FOR_INTERVALS
        print(f"\nOut-of-sample, {label}; " + (
            "95% event-clustered intervals" if enough
            else f"only {events} event(s), so point estimates only - far too few to conclude from"))
        summary = report.metric_table(part, names, n_resamples=args.resamples)
        for name, row in summary.iterrows():
            log_loss, accuracy = ((row["log_loss"], row["accuracy"]) if enough else
                                  (row["log_loss"].estimate, row["accuracy"].estimate))
            print(f"  {name:22s} n={row['n']:5d}  log loss {report.format_interval(log_loss)}"
                  f"  accuracy {report.format_interval(accuracy, 3)}")
        if "market" not in summary.index or not enough:
            continue
        gap = report.versus(part, lineup.PRODUCTION_MODEL, "market", n_resamples=args.resamples)
        print(f"  {lineup.PRODUCTION_MODEL} minus market on {gap['n']} priced bouts: log loss "
              f"{report.format_interval(gap['d_log_loss'], signed=True)}")
    return 0


def _cmd_train(args: argparse.Namespace) -> int:
    from agentpredict.modeling import production

    settings = load_settings()
    conn = db.connect(settings.db_path, read_only=True)
    cutoff = date.fromisoformat(args.cutoff) if args.cutoff else None
    artifact = production.train(conn, cutoff)
    path = production.save(artifact, settings.models_dir)
    print(f"{artifact.model} trained on {artifact.n_train} decisive bouts through "
          f"{artifact.trained_through} -> {path}")
    print(json.dumps(artifact.metrics, indent=2))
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

    p = sub.add_parser(
        "sync-stats", help="add per-round statistics to recent bouts from the statistics mirror")
    p.add_argument("--max-age-minutes", type=int, default=180,
                   help="reuse a card's file fetched within this many minutes while it still "
                        "lacks statistics (default 180)")
    p.set_defaults(func=_cmd_sync_stats)

    p = sub.add_parser("sync-markets", help="archive Polymarket UFC moneyline prices")
    p.add_argument("--max-age-minutes", type=int, default=5,
                   help="reuse a listing fetched within this many minutes (default 5)")
    p.set_defaults(func=_cmd_sync_markets)

    p = sub.add_parser(
        "sync-prices", help="copy the price series of every open market matched to a bout")
    p.add_argument("--near-card-only", action="store_true",
                   help="do nothing unless a card is within a day (for the ten-minute timer)")
    p.set_defaults(func=_cmd_sync_prices)

    p = sub.add_parser(
        "forecast", help="append new or changed forecasts for upcoming bouts to the ledger")
    p.add_argument("--dry-run", action="store_true", help="show what would be issued; write nothing")
    p.add_argument("--checkpoint", type=Path, metavar="FILE",
                   help="append the ledger head to this file (commit and push it to publish)")
    p.set_defaults(func=_cmd_forecast)

    sub.add_parser(
        "grade", help="store a report card for every past card whose results are in"
    ).set_defaults(func=_cmd_grade)

    p = sub.add_parser(
        "analyze", help="write the notes that are due: price moves, then previews (local model)")
    p.add_argument("--limit", type=int, default=3, metavar="N",
                   help="notes to write in this pass (default 3; each takes the language "
                        "model about half a minute)")
    p.set_defaults(func=_cmd_analyze)

    p = sub.add_parser("verify-ledger", help="recompute the forecast ledger's hash chain")
    p.add_argument("--checkpoints", type=Path, metavar="FILE",
                   help="also require every head published in this file to be in the chain")
    p.set_defaults(func=_cmd_verify_ledger)

    p = sub.add_parser("backup", help="snapshot the database (verified) and prune old snapshots")
    p.add_argument("--dir", type=Path, help="where snapshots go (default <data_dir>/backups)")
    p.add_argument("--keep", type=int, default=14, help="snapshots to keep (default 14)")
    p.set_defaults(func=_cmd_backup)

    p = sub.add_parser("serve", help="run the website (loopback by default)")
    p.add_argument("--host", default="127.0.0.1",
                   help="address to bind (default 127.0.0.1; put a proxy in front for public use)")
    p.add_argument("--port", type=int, default=8600)
    p.set_defaults(func=_cmd_serve)

    p = sub.add_parser("load-odds", help="load historical moneylines (Kaggle ultimate-ufc CSV)")
    p.add_argument("csv", type=Path)
    p.add_argument("--report", help="write unmatched and suspect rows to this JSON file")
    p.set_defaults(func=_cmd_load_odds)

    p = sub.add_parser("rate", help="recompute fighter_rating_history and fighter_current_rating")
    p.add_argument("--as-of", help="date 'current' refers to (YYYY-MM-DD; default today)")
    p.set_defaults(func=_cmd_rate)

    p = sub.add_parser("backtest", help="run the walk-forward backtest; fill backtest_forecasts")
    p.add_argument("--resamples", type=int, default=2000,
                   help="bootstrap resamples for the summary (2000 matches docs/EXPERIMENTS.md)")
    p.set_defaults(func=_cmd_backtest)

    p = sub.add_parser("train", help="fit the production model and save a versioned artifact")
    p.add_argument("--cutoff", help="train only on bouts before this date (YYYY-MM-DD)")
    p.set_defaults(func=_cmd_train)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
