from datetime import UTC, datetime, timedelta

import httpx
import pytest

from agentpredict import db
from agentpredict.fetch import ALWAYS_REVALIDATE, Fetcher, FetchError, RobotsDisallowed
from agentpredict.rawstore import RawStore


class Harness:
    """A Fetcher wired to a scripted transport and a fake clock."""

    def __init__(self, tmp_path, handler, **kwargs):
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []
        self.clock = 0.0
        self.wall = datetime(2026, 12, 1, tzinfo=UTC)

        def transport(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return handler(request)

        self.conn = db.connect(tmp_path / "t.sqlite")
        db.migrate(self.conn)
        self.fetcher = Fetcher(
            self.conn,
            RawStore(tmp_path / "raw"),
            user_agent="TestBot/1.0",
            client=httpx.Client(transport=httpx.MockTransport(transport)),
            sleep=self._sleep,
            monotonic=lambda: self.clock,
            now=lambda: self.wall,
            **kwargs,
        )

    def _sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.clock += seconds

    def page_requests(self) -> list[str]:
        return [str(r.url) for r in self.requests if not r.url.path.endswith("robots.txt")]


def _ok(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/robots.txt":
        return httpx.Response(404)
    return httpx.Response(200, content=b"<html>page</html>", headers={"ETag": '"v1"'})


def test_fetch_stores_document_and_provenance(tmp_path):
    h = Harness(tmp_path, _ok)
    doc = h.fetcher.fetch("https://example.test/fight/1", source="src", kind="fight")
    assert doc.text == "<html>page</html>" and not doc.from_cache
    row = h.conn.execute("SELECT * FROM raw_documents WHERE doc_id = ?", (doc.doc_id,)).fetchone()
    assert (row["source"], row["kind"], row["http_status"]) == ("src", "fight", 200)
    assert row["etag"] == '"v1"' and row["size_bytes"] == len(doc.content)


def test_held_document_is_served_without_network(tmp_path):
    h = Harness(tmp_path, _ok)
    h.fetcher.fetch("https://example.test/a", source="s", kind="k")
    again = h.fetcher.fetch("https://example.test/a", source="s", kind="k")
    assert again.from_cache
    assert len(h.page_requests()) == 1


def test_stale_document_is_revalidated_and_304_reuses_blob(tmp_path):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.headers.get("If-None-Match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, content=b"body", headers={"ETag": '"v1"'})

    h = Harness(tmp_path, handler)
    first = h.fetcher.fetch("https://example.test/a", source="s", kind="k")
    h.wall += timedelta(hours=2)
    second = h.fetcher.fetch(
        "https://example.test/a", source="s", kind="k", max_age=timedelta(hours=1)
    )
    assert second.content == b"body" and not second.from_cache
    assert second.doc_id != first.doc_id
    shas = {r[0] for r in h.conn.execute("SELECT content_sha256 FROM raw_documents")}
    assert len(shas) == 1


def test_requests_to_one_host_are_spaced(tmp_path):
    h = Harness(tmp_path, _ok, min_interval_s=1.5)
    for i in range(3):
        h.fetcher.fetch(f"https://example.test/{i}", source="s", kind="k")
    assert h.sleeps == [1.5, 1.5, 1.5]  # robots.txt, then each page after the first request


def test_retries_then_succeeds_on_transient_errors(tmp_path):
    calls = {"n": 0}

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, content=b"ok")

    h = Harness(tmp_path, handler, min_interval_s=0)
    assert h.fetcher.fetch("https://example.test/a", source="s", kind="k").content == b"ok"
    assert calls["n"] == 3


def test_retry_after_header_is_honoured(tmp_path):
    calls = {"n": 0}

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, content=b"ok")

    h = Harness(tmp_path, handler, min_interval_s=0)
    h.fetcher.fetch("https://example.test/a", source="s", kind="k")
    assert 7.0 in h.sleeps


def test_persistent_failure_raises_and_stores_nothing(tmp_path):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(404)

    h = Harness(tmp_path, handler)
    with pytest.raises(FetchError) as err:
        h.fetcher.fetch("https://example.test/missing", source="s", kind="k")
    assert err.value.status == 404
    assert h.conn.execute("SELECT count(*) FROM raw_documents").fetchone()[0] == 0


def test_robots_disallow_blocks_the_request(tmp_path):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
        return httpx.Response(200, content=b"ok")

    h = Harness(tmp_path, handler)
    with pytest.raises(RobotsDisallowed):
        h.fetcher.fetch("https://example.test/private/x", source="s", kind="k")
    assert h.page_requests() == []
    assert h.fetcher.fetch("https://example.test/public", source="s", kind="k").content == b"ok"


def test_unreachable_robots_fails_closed(tmp_path):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(503)
        return httpx.Response(200, content=b"ok")

    h = Harness(tmp_path, handler)
    with pytest.raises(RobotsDisallowed):
        h.fetcher.fetch("https://example.test/a", source="s", kind="k")


def test_always_revalidate_hits_network_every_time(tmp_path):
    h = Harness(tmp_path, _ok)
    for _ in range(2):
        h.fetcher.fetch("https://example.test/a", source="s", kind="k", max_age=ALWAYS_REVALIDATE)
    assert len(h.page_requests()) == 2
