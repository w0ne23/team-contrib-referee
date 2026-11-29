"""분석 생성, 진행률 조회, 주간 활동 데이터 API."""

import json
import secrets
import string
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection

from . import github
from .db import get_conn

router = APIRouter(prefix="/api/analyses", tags=["analyses"])

DEFAULT_WEIGHTS = {"code": 40, "pr": 20, "review": 15, "consistency": 15, "issue": 10}
FRESH_FOR = timedelta(minutes=10)   # 이 시간 안에 수집한 레포는 다시 수집하지 않는다
_SLUG_CHARS = string.ascii_lowercase + string.digits


class CreateAnalysis(BaseModel):
    repo_url: str = Field(..., examples=["https://github.com/owner/repo"])


def _new_slug() -> str:
    return "".join(secrets.choice(_SLUG_CHARS) for _ in range(10))


def _get_analysis(conn: Connection, slug: str):
    row = conn.execute(
        text(
            """
            SELECT a.id, a.repo_id, a.public_slug, a.status, a.created_at,
                   r.owner, r.name, r.default_branch, r.last_synced_at
            FROM analyses a JOIN repositories r ON r.id = a.repo_id
            WHERE a.public_slug = :s
            """
        ),
        {"s": slug},
    ).mappings().first()
    if not row:
        raise HTTPException(404, "분석을 찾을 수 없습니다.")
    return row


@router.post("", status_code=201)
def create_analysis(body: CreateAnalysis, conn: Connection = Depends(get_conn)):
    ref = github.parse_repo_url(body.repo_url)
    if not ref:
        raise HTTPException(400, "GitHub 레포 주소 형식이 아닙니다. 예: https://github.com/owner/repo")

    try:
        repo = github.get_json(conn, f"/repos/{ref.owner}/{ref.name}")
    except github.GitHubError as e:
        if e.status == 404:
            raise HTTPException(404, "레포를 찾을 수 없습니다. 주소를 확인하거나, 비공개 레포라면 공개로 바꿔 주세요.")
        raise HTTPException(502, f"GitHub 오류: {e}")
    except github.RateLimited:
        raise HTTPException(429, "GitHub 호출 한도에 걸렸습니다. 잠시 후 다시 시도해 주세요.")

    owner, name = repo["owner"]["login"], repo["name"]   # GitHub가 돌려준 정확한 대소문자
    conn.execute(
        text(
            """
            INSERT INTO repositories (owner, name, default_branch) VALUES (:o, :n, :b)
            ON DUPLICATE KEY UPDATE default_branch = VALUES(default_branch), id = LAST_INSERT_ID(id)
            """
        ),
        {"o": owner, "n": name, "b": repo.get("default_branch")},
    )
    repo_id = conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()

    # 수집 작업이 필요한지 판단: 이미 진행 중이면 합류, 최근에 끝났으면 바로 ready
    active = conn.execute(
        text("SELECT id FROM sync_jobs WHERE repo_id = :r AND status IN ('queued','running') LIMIT 1"),
        {"r": repo_id},
    ).first()
    fresh = conn.execute(
        text("SELECT last_synced_at > NOW() - INTERVAL :m MINUTE FROM repositories WHERE id = :r"),
        {"r": repo_id, "m": int(FRESH_FOR.total_seconds() // 60)},
    ).scalar()

    status = "pending"
    if not active and fresh:
        status = "ready"
    elif not active:
        conn.execute(
            text("INSERT INTO sync_jobs (repo_id, stage) VALUES (:r, 'contributors')"),
            {"r": repo_id},
        )

    slug = _new_slug()
    conn.execute(
        text(
            """
            INSERT INTO analyses (repo_id, public_slug, weights, status)
            VALUES (:r, :s, :w, :st)
            """
        ),
        {"r": repo_id, "s": slug, "w": json.dumps(DEFAULT_WEIGHTS), "st": status},
    )
    return {"slug": slug, "status": status, "repo": {"owner": owner, "name": name}}


@router.get("/{slug}")
def get_analysis(slug: str, conn: Connection = Depends(get_conn)):
    a = _get_analysis(conn, slug)
    job = conn.execute(
        text(
            """
            SELECT stage, status, progress, error FROM sync_jobs
            WHERE repo_id = :r ORDER BY id DESC LIMIT 1
            """
        ),
        {"r": a["repo_id"]},
    ).mappings().first()
    return {
        "slug": a["public_slug"],
        "status": a["status"],
        "repo": {
            "owner": a["owner"],
            "name": a["name"],
            "url": f"https://github.com/{a['owner']}/{a['name']}",
            # DB 시간은 UTC(MySQL/RDS 기본값). 브라우저가 현지 시간으로 바꿀 수 있게 Z를 붙인다.
            "last_synced_at": a["last_synced_at"].isoformat() + "Z" if a["last_synced_at"] else None,
        },
        "job": dict(job) if job else None,
    }


@router.get("/{slug}/weekly")
def get_weekly(slug: str, conn: Connection = Depends(get_conn)):
    """팀원별 주간 커밋·추가·삭제. 첫 활동 주부터 마지막 활동 주까지 빈 주는 0으로 채운다."""
    a = _get_analysis(conn, slug)
    if a["status"] != "ready":
        raise HTTPException(409, "아직 수집 중입니다.")

    rows = conn.execute(
        text(
            """
            SELECT i.id AS identity_id, i.github_login, i.avatar_url,
                   w.week_start, w.commits, w.additions, w.deletions
            FROM weekly_stats w JOIN identities i ON i.id = w.identity_id
            WHERE w.repo_id = :r
            ORDER BY w.week_start
            """
        ),
        {"r": a["repo_id"]},
    ).mappings().all()

    if not rows:
        return {"weeks": [], "members": []}

    first, last = rows[0]["week_start"], rows[-1]["week_start"]
    weeks = []
    d = first
    while d <= last:
        weeks.append(d)
        d += timedelta(days=7)
    index = {w: i for i, w in enumerate(weeks)}

    members: dict[int, dict] = {}
    for r in rows:
        m = members.setdefault(
            r["identity_id"],
            {
                "login": r["github_login"],
                "avatar_url": r["avatar_url"],
                "commits": [0] * len(weeks),
                "additions": [0] * len(weeks),
                "deletions": [0] * len(weeks),
            },
        )
        i = index[r["week_start"]]
        m["commits"][i] = r["commits"]
        m["additions"][i] = r["additions"]
        m["deletions"][i] = r["deletions"]

    result = []
    for m in members.values():
        m["total_commits"] = sum(m["commits"])
        m["total_lines"] = sum(m["additions"]) + sum(m["deletions"])
        m["active_weeks"] = sum(1 for c, a_, d_ in zip(m["commits"], m["additions"], m["deletions"]) if c or a_ or d_)
        result.append(m)
    result.sort(key=lambda m: m["total_commits"], reverse=True)

    return {"weeks": [w.isoformat() for w in weeks], "members": result}
