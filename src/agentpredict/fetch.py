"""Polite, cached, provenance-recording HTTP fetching.

Every network read the platform makes goes through :class:`Fetcher`, which
guarantees the behaviours we owe the sites we read and ourselves:

* an honest User-Agent and robots.txt compliance;
* a minimum interval between requests to the same host;
* bounded retries with backoff, honouring ``Retry-After``;
* a local cache — a document already held (and fresh enough) is never
  re-requested, and unchanged documents are revalidated with ETag /
  Last-Modified instead of re-downloaded;
* provenance — every fetch is recorded in ``raw_documents`` and its bytes kept
  in the raw store, so normalized rows can cite the exact document they came
  from and parsers can be re-run offline.
"""

from __future__ import annotations

import sqlite3
import time
import urllib.robotparser
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx

from agentpredict.rawstore import RawStore

FOREVER = None  # max_age value: a held copy never goes stale (immutable documents)
ALWAYS_REVALIDATE = timedelta(0)

_RETRY_STATUSES = {429, 500, 502, 503, 504}


class FetchError(Exception):
    def __init__(self, url: str, message: str, status: int | None = None) -> None:
        super().__init__(f"{message}: {url}")
        self.url = url
        self.status = status


class RobotsDisallowed(FetchError):
    pass


@dataclass(frozen=True)
class Document:
    doc_id: int
    url: str
    content: bytes
    fetched_at: datetime
    from_cache: bool

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


class Fetcher:
    def __init__(
        self,
        conn: sqlite3.Connection,
        store: RawStore,
        *,
        user_agent: str,
        min_interval_s: float = 1.5,
        max_attempts: int = 4,
        timeout_s: float = 30.0,
        respect_robots: bool = True,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._conn = conn
        self._store = store
        self._user_agent = user_agent
        self._min_interval_s = min_interval_s
        self._max_attempts = max_attempts
        self._respect_robots = respect_robots
        self._client = client or httpx.Client(
            timeout=timeout_s, follow_redirects=True, headers={"User-Agent": user_agent}
        )
        self._sleep = sleep
        self._monotonic = monotonic
        self._now = now
        self._last_request_at: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self.network_requests = 0

    # ── public API ───────────────────────────────────────────────────────────

    def fetch(
        self,
        url: str,
        *,
        source: str,
        kind: str,
        max_age: timedelta | None = FOREVER,
    ) -> Document:
        """Return the document at ``url``, from the local copy when fresh enough.

        ``max_age=FOREVER`` (default) suits immutable pages such as a completed
        fight; pass a timedelta for pages that change (schedules, profiles).
        """
        held = self._latest(url)
        if held is not None and self._is_fresh(held, max_age):
            return self._document(held, from_cache=True)

        self._check_robots(url)
        headers = {}
        if held is not None:
            if held["etag"]:
                headers["If-None-Match"] = held["etag"]
            if held["last_modified"]:
                headers["If-Modified-Since"] = held["last_modified"]

        response = self._request(url, headers)
        fetched_at = self._now()

        if response.status_code == 304 and held is not None:
            sha, size = held["content_sha256"], held["size_bytes"]
            etag, last_modified = held["etag"], held["last_modified"]
            content = self._store.get(sha)
        elif response.status_code == 200:
            content = response.content
            sha, size = self._store.put(content), len(content)
            etag = response.headers.get("ETag")
            last_modified = response.headers.get("Last-Modified")
        else:
            raise FetchError(url, f"HTTP {response.status_code}", response.status_code)

        cur = self._conn.execute(
            """INSERT INTO raw_documents
                   (source, kind, url, fetched_at, http_status, content_sha256,
                    size_bytes, etag, last_modified)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (source, kind, url, _iso(fetched_at), response.status_code, sha, size,
             etag, last_modified),
        )
        self._conn.commit()
        return Document(cur.lastrowid, url, content, fetched_at, from_cache=False)

    # ── internals ────────────────────────────────────────────────────────────

    def _latest(self, url: str) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM raw_documents WHERE url = ? ORDER BY fetched_at DESC, doc_id DESC LIMIT 1",
            (url,),
        ).fetchone()

    def _is_fresh(self, row: sqlite3.Row, max_age: timedelta | None) -> bool:
        if max_age is None:
            return True
        return self._now() - _parse_iso(row["fetched_at"]) < max_age

    def _document(self, row: sqlite3.Row, *, from_cache: bool) -> Document:
        return Document(
            doc_id=row["doc_id"],
            url=row["url"],
            content=self._store.get(row["content_sha256"]),
            fetched_at=_parse_iso(row["fetched_at"]),
            from_cache=from_cache,
        )

    def _throttle(self, host: str) -> None:
        last = self._last_request_at.get(host)
        if last is not None:
            wait = self._min_interval_s - (self._monotonic() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_request_at[host] = self._monotonic()

    def _request(self, url: str, headers: dict[str, str]) -> httpx.Response:
        host = urlsplit(url).netloc
        last_error: Exception | None = None
        for attempt in range(self._max_attempts):
            self._throttle(host)
            self.network_requests += 1
            try:
                response = self._client.get(url, headers=headers)
            except httpx.TransportError as exc:
                last_error = exc
                self._sleep(self._backoff(attempt, None))
                continue
            if response.status_code in _RETRY_STATUSES and attempt + 1 < self._max_attempts:
                last_error = FetchError(url, f"HTTP {response.status_code}", response.status_code)
                self._sleep(self._backoff(attempt, response.headers.get("Retry-After")))
                continue
            return response
        raise FetchError(url, f"giving up after {self._max_attempts} attempts ({last_error})")

    @staticmethod
    def _backoff(attempt: int, retry_after: str | None) -> float:
        if retry_after and retry_after.isdigit():
            return min(float(retry_after), 300.0)
        return min(2.0 * (2**attempt), 60.0)

    def _check_robots(self, url: str) -> None:
        if not self._respect_robots:
            return
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            self._robots[origin] = self._load_robots(origin)
        parser = self._robots[origin]
        if parser is not None and not parser.can_fetch(self._user_agent, url):
            raise RobotsDisallowed(url, "disallowed by robots.txt")

    def _load_robots(self, origin: str) -> urllib.robotparser.RobotFileParser | None:
        """Fetch and parse robots.txt. A missing file (4xx) means no restrictions;
        an unreachable one (5xx / network) is treated as disallow-all for this run."""
        parser = urllib.robotparser.RobotFileParser()
        self._throttle(urlsplit(origin).netloc)
        self.network_requests += 1
        try:
            response = self._client.get(f"{origin}/robots.txt")
        except httpx.TransportError:
            parser.parse(["User-agent: *", "Disallow: /"])
            return parser
        if 400 <= response.status_code < 500:
            return None
        if response.status_code != 200:
            parser.parse(["User-agent: *", "Disallow: /"])
            return parser
        parser.parse(response.text.splitlines())
        return parser
