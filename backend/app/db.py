from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from .config import get_settings

engine = create_engine(
    get_settings().sqlalchemy_url,
    pool_pre_ping=True,   # RDS가 유휴 연결을 끊어도 자동 재연결
    pool_recycle=1800,
    # MySQL 기본값(REPEATABLE READ)은 트랜잭션 첫 조회 시점의 스냅샷만 보여 준다.
    # 잠금을 기다린 뒤 다른 요청이 방금 커밋한 행을 봐야 하므로 READ COMMITTED를 쓴다.
    isolation_level="READ COMMITTED",
)


def get_conn() -> Iterator[Connection]:
    """FastAPI 의존성: 요청마다 트랜잭션 하나."""
    with engine.begin() as conn:
        yield conn


def ping() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
