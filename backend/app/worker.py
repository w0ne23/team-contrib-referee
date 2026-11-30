"""수집 워커. 실행: cd backend && python -m app.worker

sync_jobs 테이블을 작업 큐로 사용한다. 단계(collectors.PIPELINE)를 하나 끝낼 때마다 다음 단계를 넣는다.
- SELECT ... FOR UPDATE SKIP LOCKED로 한 건씩 집기 때문에 워커를 여러 대 띄워도 같은 작업을 중복 처리하지 않는다.
- GitHub가 통계를 계산 중(202)이거나 호출 한도에 걸리면 run_after를 미뤄 다시 대기열에 넣는다.
- 워커가 작업 중에 죽으면 STALE_AFTER가 지난 running 작업을 다시 queued로 돌린다.
"""

import logging
import signal
import time

from sqlalchemy import text
from . import github, people
from .collectors import PIPELINE, STAGE_NAMES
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
        # locked_at도 갱신: 오래 걸리는 단계가 "멈춘 작업"으로 오인되어 다른 워커에게 넘어가지 않도록
        conn.execute(
            text("UPDATE sync_jobs SET progress = :p, locked_at = NOW() WHERE id = :id"),
            {"p": progress, "id": job_id},
        )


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
    """단계를 끝낸다. 성공이면 다음 단계를 대기열에 넣고, 마지막 단계였으면 분석을 ready로 바꾼다."""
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
        if not ok:
            conn.execute(
                text("UPDATE analyses SET status = 'failed' WHERE repo_id = :r AND status = 'pending'"),
                {"r": job["repo_id"]},
            )
            return

        i = STAGE_NAMES.index(job["stage"])
        if i + 1 < len(STAGE_NAMES):
            conn.execute(
                text("INSERT INTO sync_jobs (repo_id, stage) VALUES (:r, :s)"),
                {"r": job["repo_id"], "s": STAGE_NAMES[i + 1]},
            )
        else:
            conn.execute(text("UPDATE repositories SET last_synced_at = NOW() WHERE id = :r"), {"r": job["repo_id"]})
            waiting = conn.execute(
                text("SELECT id FROM analyses WHERE repo_id = :r AND status = 'pending'"), {"r": job["repo_id"]}
            ).scalars().all()
            for analysis_id in waiting:   # ready로 바꾸기 전에 팀원 묶음을 만들어 둔다
                people.build_contributors(conn, analysis_id, job["repo_id"])
            conn.execute(
                text("UPDATE analyses SET status = 'ready' WHERE repo_id = :r AND status = 'pending'"),
                {"r": job["repo_id"]},
            )


# ---------------------------------------------------------------- 메인 루프

def run_job(job: dict) -> None:
    handler = dict(PIPELINE).get(job["stage"])
    if handler is None:
        finish(job, ok=False, error=f"unknown stage {job['stage']}")
        return
    try:
        handler(job, lambda p: set_progress(job["id"], p))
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
