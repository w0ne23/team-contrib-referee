"""수집 워커. 실행: cd backend && python -m app.worker

sync_jobs 테이블을 작업 큐로 사용한다.
- SELECT ... FOR UPDATE SKIP LOCKED로 한 건씩 집기 때문에 워커를 여러 대 띄워도 같은 작업을 중복 처리하지 않는다.
- GitHub가 통계를 계산 중(202)이거나 호출 한도에 걸리면 run_after를 미뤄 다시 대기열에 넣는다.
- 워커가 작업 중에 죽으면 STALE_AFTER가 지난 running 작업을 다시 queued로 돌린다.
"""

import logging
import signal
import time
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.engine import Connection

from . import github
from .db import engine

log = logging.getLogger("worker")

POLL_INTERVAL = 1.0        # 대기열이 비었을 때 확인 주기(초)
MAX_ATTEMPTS = 6           # 일반 오류 재시도 횟수
MAX_NOT_READY = 15         # GitHub 통계 계산 대기(202) 최대 횟수
STALE_AFTER_MIN = 10

_running = True


def _stop(*_):
    global _running
    _running = False


# ---------------------------------------------------------------- 큐 조작

def pick_job() -> dict | None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                UPDATE sync_jobs SET status = 'queued', locked_at = NULL
                WHERE status = 'running' AND locked_at < NOW() - INTERVAL :m MINUTE
                """
            ),
            {"m": STALE_AFTER_MIN},
        )
        row = conn.execute(
            text(
                """
                SELECT j.id, j.repo_id, j.stage, j.attempts, r.owner, r.name
                FROM sync_jobs j JOIN repositories r ON r.id = j.repo_id
                WHERE j.status = 'queued' AND j.run_after <= NOW()
                ORDER BY j.id
                LIMIT 1
                FOR UPDATE OF j SKIP LOCKED
                """
            )
        ).mappings().first()
        if not row:
            return None
        conn.execute(
            text("UPDATE sync_jobs SET status = 'running', locked_at = NOW() WHERE id = :id"),
            {"id": row["id"]},
        )
        return dict(row)


def set_progress(job_id: int, progress: int) -> None:
    with engine.begin() as conn:
        conn.execute(text("UPDATE sync_jobs SET progress = :p WHERE id = :id"), {"p": progress, "id": job_id})


def requeue(job_id: int, delay_sec: int, error: str, count_attempt: bool) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                UPDATE sync_jobs
                SET status = 'queued', locked_at = NULL, error = :e,
                    attempts = attempts + :inc,
                    run_after = NOW() + INTERVAL :d SECOND
                WHERE id = :id
                """
            ),
            {"id": job_id, "d": delay_sec, "e": error, "inc": 1 if count_attempt else 0},
        )


def finish(job: dict, ok: bool, error: str | None = None) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                UPDATE sync_jobs SET status = :s, progress = IF(:ok, 100, progress),
                       error = :e, locked_at = NULL
                WHERE id = :id
                """
            ),
            {"s": "done" if ok else "failed", "ok": ok, "e": error, "id": job["id"]},
        )
        if ok:
            conn.execute(text("UPDATE repositories SET last_synced_at = NOW() WHERE id = :r"), {"r": job["repo_id"]})
        # 이 레포를 기다리던 분석들의 상태를 갱신
        conn.execute(
            text("UPDATE analyses SET status = :s WHERE repo_id = :r AND status = 'pending'"),
            {"s": "ready" if ok else "failed", "r": job["repo_id"]},
        )


# ---------------------------------------------------------------- 단계별 수집

def upsert_identity(conn: Connection, repo_id: int, author: dict) -> int:
    login = author["login"]
    conn.execute(
        text(
            """
            INSERT INTO identities (repo_id, identity_key, github_login, avatar_url)
            VALUES (:r, :k, :l, :a)
            ON DUPLICATE KEY UPDATE avatar_url = VALUES(avatar_url), id = LAST_INSERT_ID(id)
            """
        ),
        {"r": repo_id, "k": f"gh:{login}", "l": login, "a": author.get("avatar_url")},
    )
    return conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()


def collect_contributors(job: dict) -> None:
    """/stats/contributors 한 번 호출로 사람별 주간 커밋·추가·삭제를 저장한다."""
    path = f"/repos/{job['owner']}/{job['name']}/stats/contributors"
    with engine.begin() as conn:
        data = github.get_json(conn, path)
    set_progress(job["id"], 50)

    with engine.begin() as conn:
        conn.execute(text("DELETE FROM weekly_stats WHERE repo_id = :r"), {"r": job["repo_id"]})
        rows = []
        for item in data or []:
            author = item.get("author")
            if not author:  # 탈퇴한 계정 등은 author가 null
                continue
            identity_id = upsert_identity(conn, job["repo_id"], author)
            for w in item["weeks"]:
                if w["c"] == 0 and w["a"] == 0 and w["d"] == 0:
                    continue
                rows.append(
                    {
                        "r": job["repo_id"],
                        "i": identity_id,
                        "w": datetime.fromtimestamp(w["w"], tz=timezone.utc).date(),  # 주 시작(일요일, UTC)
                        "c": w["c"],
                        "a": w["a"],
                        "d": w["d"],
                    }
                )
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
    log.info("contributors %s/%s: %d people, %d active weeks", job["owner"], job["name"], len(data or []), len(rows))


STAGES = {
    "contributors": collect_contributors,
}


# ---------------------------------------------------------------- 메인 루프

def run_job(job: dict) -> None:
    handler = STAGES.get(job["stage"])
    if handler is None:
        finish(job, ok=False, error=f"unknown stage {job['stage']}")
        return
    try:
        handler(job)
        finish(job, ok=True)
    except github.StatsNotReady:
        if job["attempts"] + 1 >= MAX_NOT_READY:
            finish(job, ok=False, error="GitHub 통계 계산이 오래 걸립니다. 잠시 후 다시 시도해 주세요.")
        else:
            log.info("job %s: stats not ready, retry in 3s", job["id"])
            requeue(job["id"], 3, "GitHub가 통계를 계산 중", count_attempt=True)
    except github.RateLimited as e:
        wait = max(10, (e.reset_at or 0) - int(time.time())) if e.reset_at else 60
        log.warning("job %s: rate limited, retry in %ss", job["id"], wait)
        requeue(job["id"], wait, "GitHub 호출 한도 초과, 대기 중", count_attempt=False)
    except github.GitHubError as e:
        finish(job, ok=False, error=f"GitHub {e.status}: {e}")
    except Exception as e:  # 네트워크 오류 등
        log.exception("job %s failed", job["id"])
        if job["attempts"] + 1 >= MAX_ATTEMPTS:
            finish(job, ok=False, error=str(e)[:500])
        else:
            requeue(job["id"], 5 * (2 ** job["attempts"]), str(e)[:500], count_attempt=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log.info("worker started")
    while _running:
        job = pick_job()
        if job is None:
            time.sleep(POLL_INTERVAL)
            continue
        log.info("job %s: %s %s/%s (attempt %d)", job["id"], job["stage"], job["owner"], job["name"], job["attempts"] + 1)
        run_job(job)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
