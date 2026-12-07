# Operations (v2 platform)

How the v2 data stays current and its ledger checkpoints reach GitHub
without anyone watching, and how the v2 site is put on the public address.
The timers touch nothing that is live.
The scripts in `ops/web/` that do are marked below and need the owner's
approval each time.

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
these two timers and the publish timer below, and `ops/uninstall-timer.sh`
removes all three.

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
committed and pushed**, which the publish timer does (next section); the
pass itself never commits or pushes.

Settings (environment variables, all optional): `AP_DATA_DIR`,
`AP_CHECKPOINTS`, `AP_SCHEDULE_MAX_AGE_MINUTES` (default 360),
`AP_BACKUPS_KEPT` (default 14), `AP_OLLAMA_URL` (default
`http://127.0.0.1:11434`), `AP_ANALYSIS_MODEL` (default
`gemma4:26b-a4b-it-qat`).

## Publishing the checkpoints

`ops/publish.sh --merge` runs twice a day (`agentpredict-publish.timer`:
11:56 and 23:56 UTC, the first four minutes before the lock on the day of a
card). It needs no session and nobody watching:

1. If `ledger/checkpoints.jsonl` has new lines, it commits that file and no
   other, after checking that every line is complete and that no line
   already committed was changed.
2. It pushes the work branch (`samad`), never with force. Commits a session
   made there and did not push go out with it.
3. If the checkpoint file is then the only difference between `samad` and
   `main`, it opens a pull request, waits for CI (five minutes at most) and
   merges it. If anything else differs it stops after the push: code reaches
   `main` only through a pull request somebody made.

It does nothing, and says why, when the working copy is on another branch
or in the middle of a merge or rebase (exit 3), and it leaves alone whatever
else is modified or staged there. A failed step (exit 1) is tried again at
the next run; `systemctl --user --failed` and
`journalctl --user -u agentpredict-publish.service -n 30` show it. It uses
the login `gh` already has on this machine. `ops/publish.sh --dry-run
--merge` says what a run would do. Settings: `AP_PUBLISH_BRANCH` (default
`samad`), `AP_PUBLISH_BASE` (`main`), `AP_PUBLISH_REMOTE` (`origin`),
`AP_PUBLISH_WAIT` (seconds to wait for CI, 300).

## The timer

`ops/systemd/agentpredict-refresh.timer` runs the pass at seven minutes past
every hour and once more at 11:50 UTC, so the last prices before the lock are
in the ledger. It is a systemd *user* unit: no root, and it survives logout
because lingering is enabled for this account. The unit files assume the
repository is at `~/AgentPredict`.

```bash
ops/install-timer.sh                                   # link, enable, start
systemctl --user list-timers 'agentpredict-*'
journalctl --user -u agentpredict-refresh.service -n 50
systemctl --user start agentpredict-refresh.service    # run one pass now
ops/uninstall-timer.sh                                 # stop and remove
```

## The website (`ops/web/`)

The site runs as one container built from this repository. It reads the
database the timers keep current and writes nothing.

| Script | What it does | Touches the live site |
|---|---|---|
| `build.sh` | Builds the image from the working tree (locked dependency versions) and tags it `candidate` | no |
| `preview.sh start\|stop` | Runs the candidate on `127.0.0.1:8611` only | no |
| `cutover.sh` | The first switch: stops the legacy `ap-dash` container (kept, not removed) and starts `ap-web` answering to the same name | **yes** |
| `release.sh` | Later updates: replaces `ap-web` with a new image; starts the previous image again if the new one does not answer | **yes** |
| `rollback.sh` | Removes `ap-web` and starts `ap-dash` again, with the rest of the legacy stack if it was retired | **yes** |
| `retire-legacy.sh` | Stops the five legacy containers nothing reaches any more (kept, restart policy `no`) | **yes** |

Those that touch the live site only describe what they would do unless
given `--yes-switch-production`. **Run them with that flag only when the
owner has said so.** What the owner has said (2026-12-06): `release.sh` may
be run for work that is merged, without asking, as long as he is sent a
notification saying what was released; the legacy containers may be retired
after a few quiet days on v2. A rollback still needs his word.

Why no change at Cloudflare is needed: the tunnel sends
`agentpredictmma.com` to `http://ap-dash:80` on the container network
`agentpredict_net`. `ap-web` joins that network with the alias `ap-dash`
once the legacy container of that name is stopped.

`cutover.sh` checks the image on that network before changing anything,
then after the switch checks that the name answers as the v2 site inside
the network and at the public address. If either check fails it removes
`ap-web` and starts `ap-dash` again by itself. The whole sequence (a failed
switch backing out, a good switch, a release, a rollback) was rehearsed on
2026-12-06 on a throwaway network with stand-in containers
(`AP_OLD`, `AP_NEW`, `AP_NET`, `AP_ALIAS`, `AP_TUNNEL=`, `AP_PUBLIC_URL=`
select them); what a rehearsal cannot show is the tunnel itself picking up
the new address, which is what the public check after the switch is for.

How the container is run: read-only root filesystem, every capability
dropped but binding port 80, no new privileges, logs capped at 10 MB, port
published on `127.0.0.1:8610` only. The data directory is mounted writable
because SQLite in WAL mode must be able to create its `-shm` file beside
the database; the site opens the database read-only. SELinux labelling is
off for this one container so that the data directory does not have to be
relabelled. The legacy container's restart policy is set to `no` at the
switch (a reboot would otherwise start both) and back to `always` by a
rollback. The other legacy containers are left running; nothing reaches
them once `ap-dash` is stopped, and stopping them is a separate decision.

After the switch, a change to the site is live only after
`ops/web/build.sh && ops/web/release.sh --yes-switch-production`. The
timers run from the working tree as before.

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
