"""db/schema.sql을 현재 설정의 DB에 적용한다. 모든 테이블이 CREATE TABLE IF NOT EXISTS라 여러 번 실행해도 안전하다.

실행:  cd backend && ../.venv/bin/python -m scripts.init_db
배포 서버에서는 설치 스크립트가 자동으로 실행한다. (mysql 클라이언트를 따로 설치하지 않아도 됨)
"""

import re
import time

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.config import ROOT_DIR
from app.db import engine

SCHEMA = ROOT_DIR / "db" / "schema.sql"


def statements(sql: str) -> list[str]:
    """'--' 주석을 지우고 ';' 기준으로 나눈다 (schema.sql의 문자열 안에는 '--'나 ';'가 없다)."""
    body = re.sub(r"--[^\n]*", "", sql)
    return [s.strip() for s in body.split(";") if s.strip()]


def main(retries: int = 10) -> None:
    for attempt in range(1, retries + 1):   # RDS가 막 생성된 직후라면 잠시 기다린다
        try:
            with engine.begin() as conn:
                for stmt in statements(SCHEMA.read_text(encoding="utf-8")):
                    conn.exec_driver_sql(stmt)   # SQL을 그대로 보낸다 (':'를 바인딩 변수로 해석하지 않음)
                tables = conn.execute(text("SHOW TABLES")).scalars().all()
            print(f"스키마 적용 완료: 테이블 {len(tables)}개")
            return
        except OperationalError as e:   # 접속 실패만 재시도, SQL 오류는 바로 중단
            if attempt == retries:
                raise
            print(f"DB 연결 대기 중 ({attempt}/{retries}): {type(e).__name__}: {str(e)[:120]}")
            time.sleep(10)


if __name__ == "__main__":
    main()
