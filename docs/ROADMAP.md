# Roadmap

Ordered by what most improves the product for the least owner attention.
State of each item is in `RESUME.md`; reasons are in `DECISIONS.md` and
`PRODUCT.md`.

## Now: make the first graded card real (UFC 335)

1. Keep forecasts and firm market prices flowing into the ledger until the
   lock (running under the refresh timer).
2. Publish the ledger head before the card: the publish timer commits and
   pushes new lines of `ledger/checkpoints.jsonl` (`ops/publish.sh`).
3. After the card: results sync, the refresh pass stores the report card
   (`ap grade`), and the scoreboard and `/events/<slug>/report` show model
   and market on the same bouts. Built and tested on made-up results; the
   first real one is UFC 335. Read it the morning after and fix what reads
   badly.

## Next: a site worth switching the domain to

4. Report cards per event: done (stored with revisions, template wording,
   linked from the event page, the scoreboard and the sitemap).
5. Fighter index, full division lists, Atom feed and calendar file: done
   (`/fighters`, `/feed.xml`, `/calendar.ics`).
6. Home page after a card: done. The report card leads for three days
   after a card (`REPORT_LEADS_DAYS` in `web/app.py`), then the next card
   leads again. Seen so far only on made-up results.
7. Typeface: done (IBM Plex Sans is served from `static/fonts/`, 77 KB,
   Open Font License). Dark theme checked on the home, bout, fighter,
   report and method pages. Left: the dark theme on the events, ratings,
   scoreboard and search pages, and a pass with a screen reader.
8. Production packaging: the site container and the switch, release and
   rollback scripts are built and rehearsed (`ops/web/`, `ops/README.md`).
   Switched on 2026-12-06 with the owner's yes. Left: off-machine backup
   of the database, and a health check that alerts when a pass fails or the
   site is down (both need the owner to name where copies and alerts go).
9. CI: tests, lint and the checkpoint check run on every push
   (`.github/workflows/ci.yml`).

## Then: better forecasts

10. Statistics for new bouts: done (`ap sync-stats`, D-014). What is left
    is watching the supply: the pass lists bouts still waiting, and nothing
    alerts yet when that list stops shrinking (item 8).
11. Debutants, where the model is weakest. Measurements: done, found by
    name in the mirror inside `ap sync-stats`. Left: their records before
    the UFC, which the same fighter files carry (wins, losses, each bout
    with its promotion and method); storing them needs a table, and using
    them needs a backtest, for which the mirror's full database is the only
    source of how a record stood on a past date.
12. Confidence that widens with uncertainty (E-009 follow-up), and a
    market-aware blend published as its own forecaster, since it is the only
    thing that has beaten the closing line in testing.
13. Method-of-victory and distance probabilities on bout pages (the model
    exists; it needs a calibration check on the blind window before it is
    shown).
14. Price history: done for open markets (`ap sync-prices`, charts on bout
    pages, D-015). Left: backfilling closed markets from 2024 on, so past
    bouts get a chart and the market can be graded at several horizons.
15. AI analysis notes written by the local model (D-015): done (`ap analyze`,
    in every refresh pass). Left: a command to rewrite stored notes after a
    prompt change; a look at a real price-move note when one happens.

## Later: content and revenue

15. Generated scouting reports and previews under D-012 (templates for
    numbers, local model for prose, automatic checks).
16. Supporter tier (`PRODUCT.md`): waitlist first, then hosted checkout and
    capped frontier-model features if the waitlist justifies it.
17. Open-data export with a clear licence for what is ours to license.
18. Other promotions, only if UFC coverage is solid and a data source exists.

## Not planned

Betting picks, parlays, staking advice, live in-fight odds, scraped news
feeds, user accounts on the free site. Reasons in `PRODUCT.md`.
