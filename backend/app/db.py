from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from .config import get_settings

engine = create_engine(
    get_settings().database_url,
    pool_pre_ping=True,   # RDS가 유휴 연결을 끊어도 자동 재연결
    pool_recycle=1800,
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
