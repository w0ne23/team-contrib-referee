"""수집 단계별 구현. 각 함수는 job(dict)과 진행률 콜백을 받는다.

단계 순서(PIPELINE): contributors → commits → commit_details → pulls → reviews → issues
- 모든 저장은 INSERT ... ON DUPLICATE KEY UPDATE라서, 중간에 멈췄다 다시 돌려도 결과가 같다.
- 커밋 상세는 detail_fetched 플래그로 이어 받기 때문에, 호출 한도에 걸려도 처음부터 다시 하지 않는다.
"""

import logging
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.engine import Connection

from . import github
from .db import engine

log = logging.getLogger("collectors")

Progress = Callable[[int], None]

MAX_COMMIT_DETAILS = 2000   # 이보다 많은 커밋은 상세(줄 수)를 가져오지 않는다


# ---------------------------------------------------------------- identity 저장

def _upsert_identity(conn: Connection, repo_id: int, key: str, **cols) -> int:
    conn.execute(
        text(
            """
            INSERT INTO identities (repo_id, identity_key, github_login, git_email, git_name, avatar_url)
            VALUES (:r, :k, :login, :email, :name, :avatar)
            ON DUPLICATE KEY UPDATE
              github_login = COALESCE(VALUES(github_login), github_login),
              git_email    = COALESCE(git_email, VALUES(git_email)),
              git_name     = COALESCE(git_name, VALUES(git_name)),
              avatar_url   = COALESCE(VALUES(avatar_url), avatar_url),
              id = LAST_INSERT_ID(id)
            """
        ),
        {
            "r": repo_id, "k": key,
            "login": cols.get("login"), "email": cols.get("email"),
            "name": cols.get("name"), "avatar": cols.get("avatar"),
        },
    )
    return conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()


def identity_for_user(conn: Connection, repo_id: int, user: dict) -> int:
    """GitHub 계정(login)이 있는 사용자."""
    return _upsert_identity(conn, repo_id, f"gh:{user['login']}", login=user["login"], avatar=user.get("avatar_url"))


def identity_for_commit(conn: Connection, repo_id: int, c: dict) -> int:
    """커밋 작성자. GitHub 계정과 연결되지 않은 커밋은 이메일로 구분한다."""
    git_author = c["commit"]["author"] or {}
    email = (git_author.get("email") or "").lower() or None
    name = git_author.get("name")
    if c.get("author") and c["author"].get("login"):
        u = c["author"]
        return _upsert_identity(conn, repo_id, f"gh:{u['login']}", login=u["login"], email=email, name=name, avatar=u.get("avatar_url"))
    return _upsert_identity(conn, repo_id, f"email:{email or name or 'unknown'}", email=email, name=name)


def _ensure_login(conn: Connection, repo_id: int, user: dict | None) -> str | None:
    if not user or not user.get("login"):
        return None
    identity_for_user(conn, repo_id, user)
    return user["login"]


def _repo_path(job: dict) -> str:
    return f"/repos/{job['owner']}/{job['name']}"


# ---------------------------------------------------------------- 단계

def contributors(job: dict, progress: Progress) -> None:
    """/stats/contributors 한 번으로 사람별 주간 커밋·추가·삭제 (빠른 미리보기)."""
    with engine.begin() as conn:
        data = github.get_json(conn, _repo_path(job) + "/stats/contributors")
    progress(50)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM weekly_stats WHERE repo_id = :r"), {"r": job["repo_id"]})
        rows = []
        for item in data or []:
            if not item.get("author"):  # 탈퇴한 계정 등
                continue
            iid = identity_for_user(conn, job["repo_id"], item["author"])
            for w in item["weeks"]:
                if w["c"] or w["a"] or w["d"]:
                    rows.append({
                        "r": job["repo_id"], "i": iid,
                        "w": datetime.fromtimestamp(w["w"], tz=timezone.utc).date(),  # 주 시작(일요일, UTC)
                        "c": w["c"], "a": w["a"], "d": w["d"],
                    })
        if rows:
            conn.execute(
                text(
                    """
                    INSERT INTO weekly_stats (repo_id, identity_id, week_start, commits, additions, deletions)
                    VALUES (:r, :i, :w, :c, :a, :d)
                    """
                ),
                rows,
            )
    log.info("contributors %s/%s: %d people", job["owner"], job["name"], len(data or []))


def commits(job: dict, progress: Progress) -> None:
    """기본 브랜치의 커밋 목록 (작성자, 시각, 메시지, 병합 여부)."""
    try:
        with engine.begin() as conn:
            items = github.get_all(conn, _repo_path(job) + "/commits")
    except github.GitHubError as e:
        if e.status != 409:   # 409 = 커밋이 하나도 없는 빈 레포
            raise
        items = []
    progress(60)
    with engine.begin() as conn:
        for c in items:
            iid = identity_for_commit(conn, job["repo_id"], c)
            conn.execute(
                text(
                    """
                    INSERT INTO commits (repo_id, sha, identity_id, committed_at, message, is_merge)
                    VALUES (:r, :sha, :i, :at, :msg, :merge)
                    ON DUPLICATE KEY UPDATE identity_id = VALUES(identity_id)
                    """
                ),
                {
                    "r": job["repo_id"], "sha": c["sha"], "i": iid,
                    "at": github.to_mysql_dt(c["commit"]["author"]["date"]),
                    "msg": (c["commit"]["message"] or "").split("\n", 1)[0][:500],
                    "merge": len(c.get("parents", [])) > 1,
                },
            )
    log.info("commits %s/%s: %d", job["owner"], job["name"], len(items))


def commit_details(job: dict, progress: Progress) -> None:
    """병합 커밋을 뺀 커밋마다 1회 호출해 줄 수와 파일별 변경을 저장. 이어 받기 가능."""
    with engine.begin() as conn:
        todo = conn.execute(
            text(
                """
                SELECT sha FROM commits
                WHERE repo_id = :r AND is_merge = FALSE AND detail_fetched = FALSE
                ORDER BY committed_at
                LIMIT :lim
                """
            ),
            {"r": job["repo_id"], "lim": MAX_COMMIT_DETAILS},
        ).scalars().all()
    total = len(todo)
    for n, sha in enumerate(todo, 1):
        with engine.begin() as conn:
            d = github.get_json(conn, _repo_path(job) + f"/commits/{sha}")
            conn.execute(text("DELETE FROM commit_files WHERE repo_id = :r AND sha = :s"), {"r": job["repo_id"], "s": sha})
            files = d.get("files") or []
            if files:
                conn.execute(
                    text(
                        """
                        INSERT INTO commit_files (repo_id, sha, path, additions, deletions)
                        VALUES (:r, :s, :p, :a, :d)
                        """
                    ),
                    [{"r": job["repo_id"], "s": sha, "p": f["filename"][:1000], "a": f["additions"], "d": f["deletions"]} for f in files],
                )
            conn.execute(
                text(
                    """
                    UPDATE commits SET additions = :a, deletions = :d, detail_fetched = TRUE
                    WHERE repo_id = :r AND sha = :s
                    """
                ),
                {"a": d["stats"]["additions"], "d": d["stats"]["deletions"], "r": job["repo_id"], "s": sha},
            )
        if n % 5 == 0 or n == total:
            progress(int(n * 100 / total))
    log.info("commit_details %s/%s: %d fetched", job["owner"], job["name"], total)


def pulls(job: dict, progress: Progress) -> None:
    """PR 목록 (작성자, 상태, 병합 시각). 줄 수는 커밋 상세로 계산하므로 PR 상세는 부르지 않는다."""
    with engine.begin() as conn:
        items = github.get_all(conn, _repo_path(job) + "/pulls?state=all")
    progress(60)
    with engine.begin() as conn:
        for p in items:
            login = _ensure_login(conn, job["repo_id"], p.get("user"))
            conn.execute(
                text(
                    """
                    INSERT INTO pull_requests (repo_id, number, author_login, title, state, merged_at, created_at)
                    VALUES (:r, :n, :l, :t, :s, :m, :c)
                    ON DUPLICATE KEY UPDATE title = VALUES(title), state = VALUES(state), merged_at = VALUES(merged_at)
                    """
                ),
                {
                    "r": job["repo_id"], "n": p["number"], "l": login, "t": (p.get("title") or "")[:500],
                    "s": p["state"], "m": github.to_mysql_dt(p.get("merged_at")), "c": github.to_mysql_dt(p["created_at"]),
                },
            )
    log.info("pulls %s/%s: %d", job["owner"], job["name"], len(items))


def reviews(job: dict, progress: Progress) -> None:
    """PR마다 리뷰 목록 + 레포 전체의 코드 리뷰 코멘트."""
    with engine.begin() as conn:
        numbers = conn.execute(
            text("SELECT number FROM pull_requests WHERE repo_id = :r ORDER BY number"), {"r": job["repo_id"]}
        ).scalars().all()
    total = len(numbers) + 1
    for n, num in enumerate(numbers, 1):
        with engine.begin() as conn:
            items = github.get_all(conn, _repo_path(job) + f"/pulls/{num}/reviews")
            for rv in items:
                login = _ensure_login(conn, job["repo_id"], rv.get("user"))
                conn.execute(
                    text(
                        """
                        INSERT INTO reviews (repo_id, review_id, pr_number, reviewer_login, state, submitted_at)
                        VALUES (:r, :id, :pr, :l, :s, :at)
                        ON DUPLICATE KEY UPDATE state = VALUES(state)
                        """
                    ),
                    {"r": job["repo_id"], "id": rv["id"], "pr": num, "l": login, "s": rv.get("state"),
                     "at": github.to_mysql_dt(rv.get("submitted_at"))},
                )
        progress(int(n * 100 / total))

    with engine.begin() as conn:
        items = github.get_all(conn, _repo_path(job) + "/pulls/comments")
        _save_comments(conn, job["repo_id"], items, "review_code")
    log.info("reviews %s/%s: %d PRs", job["owner"], job["name"], len(numbers))


def issues(job: dict, progress: Progress) -> None:
    """이슈(PR 제외)와 이슈·PR 대화 코멘트."""
    with engine.begin() as conn:
        items = github.get_all(conn, _repo_path(job) + "/issues?state=all")
    progress(40)
    real = [i for i in items if "pull_request" not in i]   # 이슈 API에는 PR이 섞여 나온다
    with engine.begin() as conn:
        for i in real:
            author = _ensure_login(conn, job["repo_id"], i.get("user"))
            closer = _ensure_login(conn, job["repo_id"], i.get("closed_by"))
            conn.execute(
                text(
                    """
                    INSERT INTO issues (repo_id, number, author_login, closed_by, title, created_at, closed_at)
                    VALUES (:r, :n, :a, :c, :t, :ca, :cl)
                    ON DUPLICATE KEY UPDATE closed_by = VALUES(closed_by), closed_at = VALUES(closed_at), title = VALUES(title)
                    """
                ),
                {"r": job["repo_id"], "n": i["number"], "a": author, "c": closer, "t": (i.get("title") or "")[:500],
                 "ca": github.to_mysql_dt(i.get("created_at")), "cl": github.to_mysql_dt(i.get("closed_at"))},
            )
    progress(70)
    with engine.begin() as conn:
        comments_ = github.get_all(conn, _repo_path(job) + "/issues/comments")
        _save_comments(conn, job["repo_id"], comments_, "issue")
    log.info("issues %s/%s: %d issues, %d comments", job["owner"], job["name"], len(real), len(comments_))


def _save_comments(conn: Connection, repo_id: int, items: list, kind: str) -> None:
    for c in items:
        login = _ensure_login(conn, repo_id, c.get("user"))
        conn.execute(
            text(
                """
                INSERT INTO comments (repo_id, comment_id, author_login, kind, created_at)
                VALUES (:r, :id, :l, :k, :at)
                ON DUPLICATE KEY UPDATE author_login = VALUES(author_login)
                """
            ),
            {"r": repo_id, "id": c["id"], "l": login, "k": kind, "at": github.to_mysql_dt(c.get("created_at"))},
        )


PIPELINE: list[tuple[str, Callable[[dict, Progress], None]]] = [
    ("contributors", contributors),
    ("commits", commits),
    ("commit_details", commit_details),
    ("pulls", pulls),
    ("reviews", reviews),
    ("issues", issues),
]
STAGE_NAMES = [name for name, _ in PIPELINE]
