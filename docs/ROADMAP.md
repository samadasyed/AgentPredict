# Roadmap

Ordered by what most improves the product for the least owner attention.
State of each item is in `RESUME.md`; reasons are in `DECISIONS.md` and
`PRODUCT.md`.

## Now: make the first graded card real (UFC 335)

1. Keep forecasts and firm market prices flowing into the ledger until the
   lock (running under the refresh timer).
2. Publish the ledger head before the card. Needs the owner: a push.
3. After the card: results sync, the scoreboard grades model and market on
   the same bouts, and a per-card report page says what happened in plain
   words (template, no language model).

## Next: a site worth switching the domain to

4. Report cards per event, stored, with the model-versus-market comparison
   and the biggest misses. Linkable, one per card.
5. Fighter index and division pages that cover every rated fighter; ledger
   download (CSV and JSON) with verification instructions; Atom feed and
   calendar file for upcoming cards.
6. Home page for the week after a card (results and grades lead, next card
   below).
7. Self-host the typeface or drop it; review the dark theme page by page;
   accessibility pass with a screen reader.
8. Production packaging: one container or one user service for the site
   behind the existing tunnel, the refresh timer, off-machine backup of the
   database, a health check that alerts when a pass fails or the site is
   down. Cutover needs the owner.
9. CI: tests, lint and the checkpoint check run on every push
   (`.github/workflows/ci.yml`; written, first run happens on the first push).

## Then: better forecasts

10. Statistics for new bouts. The model's striking and grappling inputs come
    from a file that stops at the last import; new results arrive from
    Wikipedia without per-round statistics. Until the owner picks a source
    (`DATA_SOURCES.md`), fighters' rates go stale one card at a time. This is
    the largest known threat to forecast quality.
11. Pre-UFC records for debutants (Wikipedia record tables), where the model
    is weakest.
12. Confidence that widens with uncertainty (E-009 follow-up), and a
    market-aware blend published as its own forecaster, since it is the only
    thing that has beaten the closing line in testing.
13. Method-of-victory and distance probabilities on bout pages (the model
    exists; it needs a calibration check on the blind window before it is
    shown).
14. Polymarket price history backfill, so line movement can be charted and
    the market can be graded at several horizons.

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
