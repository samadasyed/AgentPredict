# Operations (v2 platform)

How the v2 data stays current without anyone watching it. Nothing here touches
the legacy `ap-*` containers or serves anything publicly.

## The refresh pass

`ops/refresh.sh` is one complete pass, safe to run by hand at any time:

| Step | Command | On failure |
|---|---|---|
| 1. Check the ledger and every published head | `ap verify-ledger --checkpoints ledger/checkpoints.jsonl` | **stop, exit 2**: nothing is written to a ledger that does not verify |
| 2. Schedule and results (Wikipedia; pages re-read at most every 6 h) | `ap sync-schedule --max-age-minutes 360` | reported, pass continues |
| 3. Per-round statistics and fighter measurements for recent cards (statistics mirror; a card's file re-read at most every 3 h while it lacks anything, daily after) | `ap sync-stats` | reported, pass continues |
| 4. Market prices (Polymarket) | `ap sync-markets` | reported, pass continues |
| 5. Price series of each open market matched to a bout (one small request per market, only what is new) | `ap sync-prices` | reported, pass continues |
| 6. Ratings shown on the site | `ap rate` | reported, pass continues |
| 7. Forecasts for every open bout, then a checkpoint line | `ap forecast --checkpoint ledger/checkpoints.jsonl` | reported |
| 8. Written notes for the next card: price moves first, then previews, at most 3 a pass (local language model through Ollama; a template when it is unreachable, slow or fails the check) | `ap analyze` | reported, pass continues |
| 9. Report cards for past cards whose results are in (a changed result adds a revision) | `ap grade` | reported, pass continues |
| 10. One verified snapshot per UTC day, newest 14 kept | `ap backup` | reported |

A second, lighter timer (`agentpredict-prices.timer`, every ten minutes, `ops/prices.sh`)
runs step 5 alone, and only from the day before a card to the day after it:
that is when prices move. On any other day it exits without a request. It
skips its turn while a full pass is running. `ops/install-timer.sh` installs
both timers and `ops/uninstall-timer.sh` removes both.

A pass takes about ten seconds when no note is due and up to a few minutes
when notes are written (measured at 31 to 35 seconds for each attempt at
one, 46 when the model has to be loaded first; at most three attempts a note,
and no new note is started after five minutes). A
second copy started while one is running exits immediately (`flock` on
`data/refresh.lock`). Exit status: 0 all good, 1 a step failed, 2 the ledger
check failed.

Step 8 is the only step that uses the language model, and it never fails
because of it: if Ollama does not answer within 120 seconds the note is
written from a template and the model is left alone for the rest of the pass.
A preview that fell back for that reason is tried again once it is six hours
old. The Ollama service is shared with other users of this machine; requests
are made one at a time and the model is released two minutes after the last.

Step 7 appends to the ledger only when a forecast is new or has moved by at
least 0.01, and never for a bout past its lock (12:00 UTC on the day of the
card). When the ledger grows, one line is appended to
`ledger/checkpoints.jsonl`. **That file only proves anything once it is
committed and pushed**: the timer does not commit or push.

Settings (environment variables, all optional): `AP_DATA_DIR`,
`AP_CHECKPOINTS`, `AP_SCHEDULE_MAX_AGE_MINUTES` (default 360),
`AP_BACKUPS_KEPT` (default 14), `AP_OLLAMA_URL` (default
`http://127.0.0.1:11434`), `AP_ANALYSIS_MODEL` (default
`gemma4:26b-a4b-it-qat`).

## The timer

`ops/systemd/agentpredict-refresh.timer` runs the pass at seven minutes past
every hour and once more at 11:50 UTC, so the last prices before the lock are
in the ledger. It is a systemd *user* unit: no root, and it survives logout
because lingering is enabled for this account. The unit files assume the
repository is at `~/AgentPredict`.

```bash
ops/install-timer.sh                                   # link, enable, start
systemctl --user list-timers agentpredict-refresh.timer
journalctl --user -u agentpredict-refresh.service -n 50
systemctl --user start agentpredict-refresh.service    # run one pass now
ops/uninstall-timer.sh                                 # stop and remove
```

## Backups and restore

Snapshots are `data/backups/agentpredict-<UTC timestamp>.sqlite`, made with
SQLite's online backup and kept only if the ledger inside the copy verifies.
The ledger is the one thing that cannot be rebuilt from a source, so these
files matter more than anything else under `data/`.

To restore: stop the timer, move the damaged `data/agentpredict.sqlite` aside
(with its `-wal` and `-shm` files), copy a snapshot into its place, then run
`ap verify-ledger --checkpoints ledger/checkpoints.jsonl`. If the newest
checkpoint lines are missing from the restored ledger, the snapshot predates
them: those forecasts are lost and the checkpoint file must say so in a new
commit, never by editing old lines.

Snapshots live on the same disk as the database. An off-machine copy is still
to be arranged (see `docs/RESUME.md`).

## If the ledger check fails

The timer keeps running but writes nothing. Do not "fix" the ledger by hand.
Compare the database with the newest snapshot in `data/backups/`, find out
what changed it, and restore.
