"""GitHub REST API 클라이언트.

- 토큰이 있으면 인증 요청(시간당 5,000회), 없으면 비인증(시간당 60회)
- ETag를 http_cache 테이블에 저장해 두고 If-None-Match로 조건부 요청
  → 바뀌지 않은 데이터는 304로 받아 본문을 캐시에서 꺼낸다
"""

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.engine import Connection

from .config import get_settings

API = "https://api.github.com"

_REPO_URL = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/(?P<owner>[A-Za-z0-9-]{1,39})/(?P<name>[A-Za-z0-9._-]{1,100}?)(?:\.git)?/?(?:[?#].*)?$"
)
_SHORT = re.compile(r"^(?P<owner>[A-Za-z0-9-]{1,39})/(?P<name>[A-Za-z0-9._-]{1,100})$")


class GitHubError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class StatsNotReady(Exception):
    """GitHub가 통계를 아직 계산 중(202). 잠시 후 다시 요청해야 한다."""


class RateLimited(Exception):
    def __init__(self, reset_at: int | None):
        super().__init__("GitHub API rate limit exceeded")
        self.reset_at = reset_at


@dataclass
class RepoRef:
    owner: str
    name: str


def parse_repo_url(value: str) -> RepoRef | None:
    """'https://github.com/owner/name', 'github.com/owner/name.git', 'owner/name' 형태를 받는다."""
    value = value.strip()
    m = _REPO_URL.match(value) or _SHORT.match(value)
    if not m:
        return None
    return RepoRef(m.group("owner"), m.group("name"))


def _headers() -> dict[str, str]:
    h = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "team-contrib-referee",
    }
    token = get_settings().github_token
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _cache_get(conn: Connection, url: str) -> tuple[str | None, str | None]:
    row = conn.execute(
        text("SELECT etag, body FROM http_cache WHERE url_hash = :h"),
        {"h": hashlib.sha256(url.encode()).hexdigest()},
    ).first()
    return (row.etag, row.body) if row else (None, None)


def _cache_put(conn: Connection, url: str, etag: str, body: str) -> None:
    conn.execute(
        text(
            """
            INSERT INTO http_cache (url_hash, url, etag, body, fetched_at)
            VALUES (:h, :u, :e, :b, NOW())
            ON DUPLICATE KEY UPDATE etag = VALUES(etag), body = VALUES(body), fetched_at = NOW()
            """
        ),
        {"h": hashlib.sha256(url.encode()).hexdigest(), "u": url, "e": etag, "b": body},
    )


def get_json(conn: Connection, path: str) -> Any:
    """GET {API}{path}. 캐시된 ETag가 있으면 조건부 요청을 보낸다."""
    url = API + path
    etag, cached = _cache_get(conn, url)
    headers = _headers()
    if etag and cached is not None:
        headers["If-None-Match"] = etag

    r = httpx.get(url, headers=headers, timeout=20)

    if r.status_code == 304 and cached is not None:
        return json.loads(cached)
    if r.status_code == 202:
        raise StatsNotReady()
    if r.status_code == 204:
        return []  # 커밋이 없는 빈 레포
    if r.status_code in (403, 429) and r.headers.get("x-ratelimit-remaining") == "0":
        reset = r.headers.get("x-ratelimit-reset")
        raise RateLimited(int(reset) if reset else None)
    if r.status_code >= 400:
        try:
            msg = r.json().get("message", r.text)
        except ValueError:
            msg = r.text
        raise GitHubError(r.status_code, msg)

    if r.headers.get("etag"):
        _cache_put(conn, url, r.headers["etag"], r.text)
    return r.json()


PER_PAGE = 100


def get_all(conn: Connection, path: str, max_pages: int = 30) -> list:
    """목록 API를 100개씩 끝까지 넘겨 받는다. 한 페이지가 100개 미만이면 마지막 페이지."""
    sep = "&" if "?" in path else "?"
    items: list = []
    for page in range(1, max_pages + 1):
        chunk = get_json(conn, f"{path}{sep}per_page={PER_PAGE}&page={page}")
        items.extend(chunk)
        if len(chunk) < PER_PAGE:
            break
    return items


def to_mysql_dt(value: str | None) -> str | None:
    """'2026-10-11T15:24:55Z' → '2026-10-11 15:24:55' (UTC)"""
    if not value:
        return None
    return value.replace("T", " ").rstrip("Z")[:19]
