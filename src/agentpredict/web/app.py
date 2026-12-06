"""FastAPI application: every page is a pure function of the database.

Run for development (loopback only):

    uvicorn agentpredict.web.app:create_app --factory --host 127.0.0.1 --port 8600
"""

from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape

from agentpredict import db, grading
from agentpredict.config import Settings, load_settings
from agentpredict.evaluation import metrics

from . import analysis, charts, feeds, fmt, queries, reportcard
from .ratings import Ratings

HERE = Path(__file__).parent
SITE_NAME = "AgentPredict MMA"
TREND_DAYS = 7             # how far back the sparklines on a card reach
REPORT_LEADS_DAYS = 3      # how long after a card its report card leads the home page
DIVISIONS = (
    "Heavyweight", "Light Heavyweight", "Middleweight", "Welterweight", "Lightweight",
    "Featherweight", "Bantamweight", "Flyweight", "Women's Bantamweight", "Women's Flyweight",
    "Women's Strawweight",
)
_SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; "
                               "script-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                               "form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


def _asset_version() -> str:
    digest = hashlib.sha256()
    for path in sorted((HERE / "static").glob("*")):
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


class Site:
    """Shared, read-only state: settings and templates."""

    def __init__(self, settings: Settings, base_url: str, today=None) -> None:
        self.settings = settings
        self.base_url = base_url.rstrip("/")
        self._today = today
        self.env = Environment(loader=FileSystemLoader(HERE / "templates"),
                               autoescape=select_autoescape(["html", "xml"]),
                               trim_blocks=True, lstrip_blocks=True)
        self.env.filters.update(fmt.FILTERS)
        self.env.filters["who"] = queries._label
        self.env.globals.update(
            site_name=SITE_NAME, divisions=DIVISIONS, prob_bar=charts.prob_bar, sparkline=charts.sparkline,
            prob_block=charts.prob_block, factor_bar=charts.factor_bar,
            miss_text=reportcard.miss_text, chance=reportcard.chance,
            asset_version=_asset_version(),
            base_url=self.base_url)

    def today(self) -> date:
        return self._today() if self._today else date.today()

    @contextmanager
    def connect(self):
        conn = db.connect(self.settings.db_path, read_only=True)
        try:
            yield conn
        finally:
            conn.close()

    def render(self, template: str, *, status: int = 200, max_age: int = 60, **context) -> HTMLResponse:
        html = self.env.get_template(template).render(today=self.today(), **context)
        return HTMLResponse(html, status_code=status, headers={
            "Cache-Control": f"public, max-age={max_age}, s-maxage={max_age * 5}"})


def create_app(settings: Settings | None = None, *, base_url: str | None = None,
               today=None) -> FastAPI:
    site = Site(settings or load_settings(),
                base_url or os.environ.get("AP_BASE_URL", "https://agentpredictmma.com"), today)
    app = FastAPI(title=SITE_NAME, docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in _SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        path = request.url.path
        # Versioned by query string, or a font file, whose name changes if its bytes ever do.
        if path.startswith("/static/fonts/") or (path.startswith("/static/")
                                                 and request.query_params.get("v")):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    def not_found(request: Request, what: str = "page") -> HTMLResponse:
        return site.render("404.html", status=404, what=what, path=request.url.path)

    @app.exception_handler(404)
    async def handle_404(request: Request, exc):
        return not_found(request)

    def trends_for(conn, card) -> dict:
        """Seven days of market price for each scheduled bout on a card that has a market."""
        since = datetime.combine(site.today(), time(), UTC) - timedelta(days=TREND_DAYS - 1)
        return queries.market_trends(
            conn, [b.fight_id for b in card if b.status == "scheduled"], since)

    # ── home ────────────────────────────────────────────────────────────────

    @app.get("/", response_class=HTMLResponse)
    def home():
        with site.connect() as conn:
            ratings = Ratings(conn)
            today = site.today()
            event = queries.next_event(conn, today)
            card = queries.event_bouts(conn, ratings, event["event_id"]) if event else []
            recent = queries.past_events(conn, limit=1)
            results = queries.event_bouts(conn, ratings, recent[0]["event_id"]) if recent else []
            # For the first days after a card its grades lead the page; then the next card does.
            report = None
            if recent and 0 <= (today - date.fromisoformat(recent[0]["event_date"])).days <= REPORT_LEADS_DAYS:
                stored = grading.latest(conn, recent[0]["event_id"])
                if stored and stored.body["forecasters"]:
                    report = reportcard.view(stored)
            return site.render(
                "home.html", event=event, card=card, last_event=recent[0] if recent else None,
                trends=trends_for(conn, card),
                report=report, analyses=analysis.latest(conn),
                results=results, upcoming=queries.upcoming_events(conn, today),
                ledger=queries.ledger_summary(conn), counts=queries.counts(conn),
                jsonld=_event_jsonld(site, event, card) if event else None)

    # ── events ──────────────────────────────────────────────────────────────

    @app.get("/events", response_class=HTMLResponse)
    def events(year: int | None = None):
        with site.connect() as conn:
            years = queries.event_years(conn)
            year = year if year in years else (years[0] if years else None)
            return site.render("events.html", upcoming=queries.upcoming_events(conn, site.today()),
                               past=queries.past_events(conn, year=year), years=years, year=year)

    @app.get("/events/{slug}", response_class=HTMLResponse)
    def event(request: Request, slug: str):
        with site.connect() as conn:
            row = queries.event_by_slug(conn, slug)
            if row is None:
                return not_found(request, "event")
            ratings = Ratings(conn)
            card = queries.event_bouts(conn, ratings, row["event_id"])
            return site.render("event.html", event=row, card=card, trends=trends_for(conn, card),
                               has_report=grading.latest(conn, row["event_id"]) is not None,
                               cancelled=queries.cancelled_bouts(conn, ratings, row["event_id"]),
                               jsonld=_event_jsonld(site, row, card))

    @app.get("/events/{slug}/report", response_class=HTMLResponse)
    def report(request: Request, slug: str):
        with site.connect() as conn:
            row = queries.event_by_slug(conn, slug)
            card = grading.latest(conn, row["event_id"]) if row is not None else None
            if card is None:
                return not_found(request, "report card")
            return site.render("report.html", report=reportcard.view(card), max_age=300)

    @app.get("/events/{slug}/{pair}", response_class=HTMLResponse)
    def bout(request: Request, slug: str, pair: str):
        with site.connect() as conn:
            ratings = Ratings(conn)
            line, reversed_ = queries.bout_by_slugs(conn, ratings, slug, pair)
            if line is None:
                return not_found(request, "bout")
            if reversed_:
                return RedirectResponse(line.url, status_code=301)
            fighters = queries.fighters_by_ids(conn, [line.a_id, line.b_id])
            corners = []
            for fighter_id in (line.a_id, line.b_id):
                history = queries.fighter_bouts(conn, ratings, fighter_id)
                before = [b for b in history if b.status == "completed"
                          and b.event_date < line.event_date]
                before_bout = ratings.before(line.fight_id, fighter_id)
                corners.append({
                    "fighter": fighters[fighter_id], "record": queries.record_of(before, fighter_id),
                    "recent": before[:5], "stats": queries.career_stats(conn, fighter_id),
                    "rating": before_bout if before_bout is not None
                    else ratings.rating(fighter_id),
                    "rank": ratings.rank_of(fighter_id) if line.status == "scheduled" else None,
                })
            snapshot = conn.execute(
                """SELECT s.*, m.outcome0_is_a, m.venue_slug FROM markets m
                   JOIN market_snapshots s USING (market_id)
                   WHERE m.fight_id = ? ORDER BY s.observed_at DESC LIMIT 1""",
                (line.fight_id,)).fetchone()
            market_line, model_line, model_label = queries.price_lines(
                conn, line.fight_id, line.event_date)
            price_chart = charts.price_chart(market_line, model_line, name_a=line.a_name,
                                             model_label=model_label)
            written = [] if line.status == "cancelled" else analysis.for_bout(
                conn, line.fight_id, line.a_id, line.b_id)
            return site.render("bout.html", bout=line, corners=corners, snapshot=snapshot,
                               price_chart=price_chart, analyses=written,
                               meetings=queries.previous_meetings(conn, ratings, line),
                               factors=queries.model_factors(conn, line.row),
                               ledger=[f for f in line.forecasts if f.frozen])

    # ── fighters ────────────────────────────────────────────────────────────

    @app.get("/fighters", response_class=HTMLResponse)
    def fighters(letter: str = ""):
        with site.connect() as conn:
            everyone = queries.fighter_index(conn)
        letters = sorted({f.letter for f in everyone})
        letter = letter.lower() if letter.lower() in letters else (letters[0] if letters else "a")
        return site.render("fighters.html", letter=letter, letters=letters or ["a"],
                           total=len(everyone), max_age=300,
                           fighters=[f for f in everyone if f.letter == letter])

    @app.get("/fighters/{slug}", response_class=HTMLResponse)
    def fighter(request: Request, slug: str):
        with site.connect() as conn:
            row = queries.fighter_by_slug(conn, slug)
            if row is None:
                return not_found(request, "fighter")
            ratings = Ratings(conn)
            fighter_id = row["fighter_id"]
            bouts = queries.fighter_bouts(conn, ratings, fighter_id)
            done = [b for b in bouts if b.status == "completed"]
            points = ratings.history(fighter_id)
            marks = []
            for b in reversed(done):
                if b.fight_id not in points:
                    continue
                side = "a" if b.a_id == fighter_id else "b"
                result = {"draw": "D", "nc": "NC"}.get(b.outcome, "W" if b.outcome == side else "L")
                opponent = b.b_name if side == "a" else b.a_name
                marks.append(charts.RatingMark(date.fromisoformat(b.event_date),
                                               points[b.fight_id].post, f"{result} · {opponent}"))
            today = site.today()
            return site.render(
                "fighter.html", fighter=row, bouts=bouts, record=queries.record_of(done, fighter_id),
                stats=queries.career_stats(conn, fighter_id), points=points,
                current=ratings.current(fighter_id), peak=ratings.peak(fighter_id),
                rank=ratings.rank_of(fighter_id),
                chart=charts.rating_chart(marks, start=1500.0, today=today),
                noindex=len(done) < 2, jsonld=_person_jsonld(site, row))

    # ── rankings ────────────────────────────────────────────────────────────

    @app.get("/rankings", response_class=HTMLResponse)
    @app.get("/rankings/{division_slug}", response_class=HTMLResponse)
    def rankings(request: Request, division_slug: str = "lightweight"):
        division = next((d for d in DIVISIONS if fmt.slug_division(d) == division_slug), None)
        if division is None:
            return not_found(request, "division")
        with site.connect() as conn:
            ratings = Ratings(conn)
            rows = ratings.rankings(division)
            fighters = queries.fighters_by_ids(conn, [r.fighter_id for r in rows])
            return site.render("rankings.html", division=division, rows=rows, fighters=fighters,
                               canonical=f"/rankings/{division_slug}")

    # ── track record ────────────────────────────────────────────────────────

    @app.get("/scoreboard", response_class=HTMLResponse)
    def scoreboard():
        with site.connect() as conn:
            graded = queries.graded_forecasts(conn)
            rows = []
            for forecaster, items in sorted(graded.items()):
                p = [i[0] for i in items]
                y = [i[1] for i in items]
                rows.append({
                    "forecaster": forecaster, "label": queries._label(forecaster), "n": len(items),
                    "events": len({i[2] for i in items}),
                    "accuracy": metrics.accuracy(y, p), "log_loss": metrics.log_loss(y, p),
                    "brier": metrics.brier_score(y, p),
                    "chart": charts.calibration_chart(metrics.calibration_bins(y, p, n_bins=5))
                    if len(items) >= 50 else None,
                })
            rows.sort(key=lambda r: r["log_loss"])
            cards = [{"event": c.body["event"],
                      "results": [(queries._label(f["forecaster"]), reportcard.tally(f))
                                  for f in c.body["forecasters"]]}
                     for c in grading.index(conn)]
            return site.render("scoreboard.html", rows=rows, ledger=queries.ledger_summary(conn),
                               cards=cards,
                               entries=queries.ledger_entries(conn, limit=50))

    # ── everything else ─────────────────────────────────────────────────────

    @app.get("/search", response_class=HTMLResponse)
    def search(q: str = ""):
        with site.connect() as conn:
            q = q.strip()[:80]
            return site.render("search.html", q=q, results=queries.search(conn, q) if q else None,
                               noindex=True, max_age=0)

    @app.get("/methodology", response_class=HTMLResponse)
    def methodology():
        with site.connect() as conn:
            record = queries.backtest_record(conn)
            return site.render("methodology.html", counts=queries.counts(conn), max_age=3600,
                               record=record,
                               charts=[charts.calibration_chart(w.calibration) for w in record])

    @app.get("/about", response_class=HTMLResponse)
    def about():
        return site.render("about.html", max_age=3600)

    @app.get("/ledger.jsonl")
    def ledger_download():
        with site.connect() as conn:
            body = "".join(queries.ledger_export(conn))
        return Response(body, media_type="application/x-ndjson", headers={
            "Cache-Control": "public, max-age=60",
            "Content-Disposition": 'attachment; filename="ledger.jsonl"'})

    @app.get("/feed.xml")
    def feed():
        with site.connect() as conn:
            body = feeds.atom(conn, base_url=site.base_url, site_name=SITE_NAME, today=site.today())
        return Response(body, media_type="application/atom+xml",
                        headers={"Cache-Control": "public, max-age=900"})

    @app.get("/calendar.ics")
    def calendar():
        with site.connect() as conn:
            body = feeds.calendar(conn, base_url=site.base_url, site_name=SITE_NAME,
                                  today=site.today())
        return Response(body, media_type="text/calendar; charset=utf-8",
                        headers={"Cache-Control": "public, max-age=900",
                                 "Content-Disposition": 'inline; filename="ufc-cards.ics"'})

    @app.get("/robots.txt", response_class=PlainTextResponse)
    def robots():
        return f"User-agent: *\nAllow: /\nDisallow: /search\n\nSitemap: {site.base_url}/sitemap.xml\n"

    @app.get("/sitemap.xml")
    def sitemap():
        with site.connect() as conn:
            urls = ["/", "/events", "/fighters", "/scoreboard", "/methodology", "/about"]
            urls += [f"/fighters?letter={letter}" for letter in sorted(
                {f.letter for f in queries.fighter_index(conn)} - {"#"})[1:]]
            urls += [f"/rankings/{fmt.slug_division(d)}" for d in DIVISIONS]
            urls += [f"/events/{r[0]}" for r in conn.execute(
                "SELECT slug FROM events WHERE status <> 'cancelled' ORDER BY event_date DESC")]
            urls += [f"/events/{c.body['event']['slug']}/report" for c in grading.index(conn)]
            urls += [f"/events/{r[0]}/{r[1]}-vs-{r[2]}" for r in conn.execute(
                """SELECT e.slug, a.slug, b.slug FROM fights f JOIN events e USING (event_id)
                   JOIN fighters a ON a.fighter_id = f.fighter_a_id
                   JOIN fighters b ON b.fighter_id = f.fighter_b_id
                   WHERE f.status = 'scheduled' ORDER BY e.event_date""")]
            urls += [f"/fighters/{r[0]}" for r in conn.execute(
                """SELECT f.slug FROM fighters f WHERE
                     (SELECT COUNT(*) FROM fights x WHERE x.status = 'completed' AND
                        (x.fighter_a_id = f.fighter_id OR x.fighter_b_id = f.fighter_id)) >= 2""")]
        body = "".join(f"<url><loc>{site.base_url}{u}</loc></url>" for u in urls)
        return Response('<?xml version="1.0" encoding="UTF-8"?>'
                        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                        f"{body}</urlset>", media_type="application/xml",
                        headers={"Cache-Control": "public, max-age=3600"})

    @app.get("/healthz")
    def healthz():
        """Healthy means the pages can actually be served: the database answers."""
        with site.connect() as conn:
            c = queries.counts(conn)
            return {"status": "ok", "fights": c["fights"], "last_event": c["last_date"],
                    "market_as_of": c["market_as_of"]}

    return app


def _event_jsonld(site: Site, event, card) -> str:
    data = {
        "@context": "https://schema.org", "@type": "SportsEvent", "name": event["name"],
        "startDate": event["event_date"], "sport": "Mixed martial arts",
        "url": f"{site.base_url}/events/{event['slug']}",
        "eventStatus": "https://schema.org/EventScheduled",
        "organizer": {"@type": "SportsOrganization", "name": "UFC"},
        "competitor": [{"@type": "Person", "name": name,
                        "url": f"{site.base_url}/fighters/{slug}"}
                       for b in card[:1] for name, slug in ((b.a_name, b.a_slug),
                                                            (b.b_name, b.b_slug))],
    }
    if event["location"]:
        data["location"] = {"@type": "Place", "name": event["location"]}
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def _person_jsonld(site: Site, fighter) -> str:
    data = {"@context": "https://schema.org", "@type": "Person", "name": fighter["name"],
            "url": f"{site.base_url}/fighters/{fighter['slug']}", "jobTitle": "Mixed martial artist"}
    if fighter["nickname"]:
        data["alternateName"] = fighter["nickname"]
    if fighter["date_of_birth"]:
        data["birthDate"] = fighter["date_of_birth"]
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
