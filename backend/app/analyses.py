"""분석 생성·진행률, 주간 활동, 팀원(별칭 묶기), 활동 요약 API."""

import json
import secrets
import string
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection

from . import github, people
from .collectors import STAGE_NAMES
from .db import get_conn

router = APIRouter(prefix="/api/analyses", tags=["analyses"])

DEFAULT_WEIGHTS = {"code": 40, "pr": 20, "review": 15, "consistency": 15, "issue": 10}
FRESH_FOR = timedelta(minutes=10)   # 이 시간 안에 수집을 마친 레포는 다시 수집하지 않는다
_SLUG_CHARS = string.ascii_lowercase + string.digits

STAGE_LABELS = {
    "contributors": "주간 통계",
    "commits": "커밋 목록",
    "commit_details": "커밋별 변경 줄 수",
    "pulls": "PR",
    "reviews": "리뷰",
    "issues": "이슈와 코멘트",
}


class CreateAnalysis(BaseModel):
    repo_url: str = Field(..., examples=["https://github.com/owner/repo"])


class MergeBody(BaseModel):
    source_id: int
    target_id: int


class RenameBody(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=100)


# ---------------------------------------------------------------- 공통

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


def _require_ready(conn: Connection, a) -> None:
    if a["status"] != "ready":
        raise HTTPException(409, "아직 수집 중입니다.")
    people.ensure_contributors(conn, a["id"], a["repo_id"])


def _preview_ready(conn: Connection, a) -> bool:
    """주간 통계 단계가 끝났으면 나머지 수집 중에도 차트를 먼저 보여 줄 수 있다."""
    if a["status"] == "ready":
        return True
    return conn.execute(
        text("SELECT 1 FROM sync_jobs WHERE repo_id = :r AND stage = 'contributors' AND status = 'done' LIMIT 1"),
        {"r": a["repo_id"]},
    ).first() is not None


def _identity_to_contributor(conn: Connection, analysis_id: int) -> dict[int, int]:
    rows = conn.execute(
        text(
            """
            SELECT ci.identity_id, ci.contributor_id FROM contributor_identities ci
            JOIN contributors c ON c.id = ci.contributor_id WHERE c.analysis_id = :a
            """
        ),
        {"a": analysis_id},
    ).all()
    return {r.identity_id: r.contributor_id for r in rows}


# ---------------------------------------------------------------- 분석 생성·상태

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

    # 이미 수집 중이면 합류, 최근에 끝났으면 바로 ready, 아니면 첫 단계부터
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
            text("INSERT INTO sync_jobs (repo_id, stage) VALUES (:r, :s)"),
            {"r": repo_id, "s": STAGE_NAMES[0]},
        )

    slug = _new_slug()
    conn.execute(
        text("INSERT INTO analyses (repo_id, public_slug, weights, status) VALUES (:r, :s, :w, :st)"),
        {"r": repo_id, "s": slug, "w": json.dumps(DEFAULT_WEIGHTS), "st": status},
    )
    if status == "ready":   # 최근 수집 데이터를 재사용하는 경우 팀원 묶음도 바로 만든다
        analysis_id = conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()
        people.build_contributors(conn, analysis_id, repo_id)
    return {"slug": slug, "status": status, "repo": {"owner": owner, "name": name}}


@router.get("/{slug}")
def get_analysis(slug: str, conn: Connection = Depends(get_conn)):
    a = _get_analysis(conn, slug)
    job = conn.execute(
        text("SELECT stage, status, progress, error FROM sync_jobs WHERE repo_id = :r ORDER BY id DESC LIMIT 1"),
        {"r": a["repo_id"]},
    ).mappings().first()

    # 전체 진행률 = (끝난 단계 수 + 현재 단계 진행률) / 전체 단계 수
    overall = 100 if a["status"] == "ready" else 0
    if job and a["status"] == "pending":
        i = STAGE_NAMES.index(job["stage"])
        overall = int((i * 100 + job["progress"]) / len(STAGE_NAMES))

    return {
        "slug": a["public_slug"],
        "status": a["status"],
        "preview_ready": _preview_ready(conn, a),
        "repo": {
            "owner": a["owner"],
            "name": a["name"],
            "url": f"https://github.com/{a['owner']}/{a['name']}",
            # DB 시간은 UTC(MySQL/RDS 기본값). 브라우저가 현지 시간으로 바꿀 수 있게 Z를 붙인다.
            "last_synced_at": a["last_synced_at"].isoformat() + "Z" if a["last_synced_at"] else None,
        },
        "job": {
            **dict(job),
            "stage_label": STAGE_LABELS.get(job["stage"], job["stage"]),
            "stage_index": STAGE_NAMES.index(job["stage"]) + 1,
            "stage_count": len(STAGE_NAMES),
            "overall_progress": overall,
        } if job else None,
    }


# ---------------------------------------------------------------- 주간 활동

@router.get("/{slug}/weekly")
def get_weekly(slug: str, conn: Connection = Depends(get_conn)):
    """팀원별 주간 커밋·추가·삭제. 별칭 묶기가 끝났으면 묶인 팀원 단위로 합친다."""
    a = _get_analysis(conn, slug)
    if not _preview_ready(conn, a):
        raise HTTPException(409, "아직 수집 중입니다.")
    if a["status"] == "ready":
        people.ensure_contributors(conn, a["id"], a["repo_id"])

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
    rows = [r for r in rows if not people.is_bot(r["github_login"])]
    if not rows:
        return {"weeks": [], "members": []}

    first, last = rows[0]["week_start"], rows[-1]["week_start"]
    weeks = []
    d = first
    while d <= last:
        weeks.append(d)
        d += timedelta(days=7)
    index = {w: i for i, w in enumerate(weeks)}

    # 묶인 팀원이 있으면 그 단위로, 아직 없으면(수집 중) GitHub 계정 단위로
    to_contrib = _identity_to_contributor(conn, a["id"])
    names = {c["id"]: c for c in people.list_contributors(conn, a["id"])} if to_contrib else {}

    members: dict = {}
    for r in rows:
        key = to_contrib.get(r["identity_id"], f"i{r['identity_id']}")
        label = names[key]["display_name"] if key in names else r["github_login"]
        m = members.setdefault(key, {
            "id": key, "login": label, "avatar_url": r["avatar_url"],
            "commits": [0] * len(weeks), "additions": [0] * len(weeks), "deletions": [0] * len(weeks),
        })
        i = index[r["week_start"]]
        m["commits"][i] += r["commits"]
        m["additions"][i] += r["additions"]
        m["deletions"][i] += r["deletions"]

    result = list(members.values())
    for m in result:
        m["total_commits"] = sum(m["commits"])
    result.sort(key=lambda m: m["total_commits"], reverse=True)
    return {"weeks": [w.isoformat() for w in weeks], "members": result}


# ---------------------------------------------------------------- 팀원 (별칭 묶기)

@router.get("/{slug}/contributors")
def get_contributors(slug: str, conn: Connection = Depends(get_conn)):
    a = _get_analysis(conn, slug)
    _require_ready(conn, a)
    return {"contributors": people.list_contributors(conn, a["id"])}


@router.post("/{slug}/contributors/merge")
def merge_contributors(slug: str, body: MergeBody, conn: Connection = Depends(get_conn)):
    a = _get_analysis(conn, slug)
    _require_ready(conn, a)
    try:
        people.merge_contributors(conn, a["id"], body.source_id, body.target_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"contributors": people.list_contributors(conn, a["id"])}


@router.patch("/{slug}/contributors/{contributor_id}")
def rename_contributor(slug: str, contributor_id: int, body: RenameBody, conn: Connection = Depends(get_conn)):
    a = _get_analysis(conn, slug)
    _require_ready(conn, a)
    people.rename_contributor(conn, a["id"], contributor_id, body.display_name)
    return {"contributors": people.list_contributors(conn, a["id"])}


@router.post("/{slug}/contributors/reset")
def reset_contributors(slug: str, conn: Connection = Depends(get_conn)):
    """수동으로 묶은 것을 지우고 자동 규칙으로 다시 묶는다."""
    a = _get_analysis(conn, slug)
    _require_ready(conn, a)
    people.build_contributors(conn, a["id"], a["repo_id"])
    return {"contributors": people.list_contributors(conn, a["id"])}


# ---------------------------------------------------------------- 활동 요약

@router.get("/{slug}/activity")
def get_activity(slug: str, conn: Connection = Depends(get_conn)):
    """팀원별 원본 지표. 다음 단계(기여도 점수)의 입력이 된다."""
    a = _get_analysis(conn, slug)
    _require_ready(conn, a)
    repo_id = a["repo_id"]

    contributors = people.list_contributors(conn, a["id"])
    by_identity = {i["id"]: c["id"] for c in contributors for i in c["identities"]}
    by_login = {i["github_login"].lower(): c["id"] for c in contributors for i in c["identities"] if i["github_login"]}

    m = defaultdict(lambda: defaultdict(int))
    weeks = defaultdict(set)

    for r in conn.execute(
        text(
            """
            SELECT identity_id, committed_at, additions, deletions, detail_fetched
            FROM commits WHERE repo_id = :r AND is_merge = FALSE
            """
        ),
        {"r": repo_id},
    ):
        cid = by_identity.get(r.identity_id)
        if cid is None:
            continue
        m[cid]["commits"] += 1
        m[cid]["lines"] += (r.additions or 0) + (r.deletions or 0)
        weeks[cid].add(r.committed_at.isocalendar()[:2])

    pr_author = {}
    for r in conn.execute(
        text("SELECT number, author_login, merged_at FROM pull_requests WHERE repo_id = :r"), {"r": repo_id}
    ):
        pr_author[r.number] = (r.author_login or "").lower()
        cid = by_login.get(pr_author[r.number])
        if cid is not None:
            m[cid]["prs_opened"] += 1
            m[cid]["prs_merged"] += 1 if r.merged_at else 0

    for r in conn.execute(
        text("SELECT pr_number, reviewer_login, state FROM reviews WHERE repo_id = :r AND state <> 'PENDING'"),
        {"r": repo_id},
    ):
        login = (r.reviewer_login or "").lower()
        cid = by_login.get(login)
        if cid is not None and pr_author.get(r.pr_number) != login:   # 자기 PR에 단 리뷰는 제외
            m[cid]["reviews"] += 1

    for r in conn.execute(
        text("SELECT author_login, closed_by FROM issues WHERE repo_id = :r"), {"r": repo_id}
    ):
        if (cid := by_login.get((r.author_login or "").lower())) is not None:
            m[cid]["issues_opened"] += 1
        if (cid := by_login.get((r.closed_by or "").lower())) is not None:
            m[cid]["issues_closed"] += 1

    for r in conn.execute(
        text("SELECT author_login, kind FROM comments WHERE repo_id = :r"), {"r": repo_id}
    ):
        if (cid := by_login.get((r.author_login or "").lower())) is not None:
            m[cid]["review_comments" if r.kind == "review_code" else "comments"] += 1

    details = conn.execute(
        text(
            """
            SELECT SUM(is_merge = FALSE) AS total, SUM(is_merge = FALSE AND detail_fetched) AS fetched
            FROM commits WHERE repo_id = :r
            """
        ),
        {"r": repo_id},
    ).mappings().first()

    keys = ["commits", "lines", "prs_opened", "prs_merged", "reviews", "review_comments",
            "issues_opened", "issues_closed", "comments"]
    members = []
    for c in contributors:
        row = {k: m[c["id"]][k] for k in keys}
        row["active_weeks"] = len(weeks[c["id"]])
        members.append({
            "id": c["id"], "display_name": c["display_name"], "avatar_url": c["avatar_url"],
            "unlinked": any(not i["linked"] for i in c["identities"]),
            "metrics": row,
        })
    members.sort(key=lambda x: (x["metrics"]["commits"], x["metrics"]["prs_merged"]), reverse=True)
    return {
        "members": members,
        "coverage": {
            "commits_total": int(details["total"] or 0),
            "commits_with_lines": int(details["fetched"] or 0),
        },
    }
