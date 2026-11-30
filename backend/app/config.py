from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """환경변수(또는 프로젝트 루트의 .env)에서 읽는 설정.

    DB 연결은 둘 중 하나로 지정한다.
    - 로컬: DATABASE_URL 한 줄
    - 배포(RDS): DB_HOST, DB_USER, DB_PASSWORD, DB_NAME을 따로
      (비밀번호에 특수문자가 있어도 URL 인코딩을 신경 쓸 필요가 없다)
    """

    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", extra="ignore")

    database_url: str = "mysql+pymysql://referee:referee@127.0.0.1:3307/referee?charset=utf8mb4"
    db_host: str = ""
    db_port: int = 3306
    db_user: str = ""
    db_password: str = ""
    db_name: str = "referee"

    github_token: str = ""
    cors_origins: str = "http://localhost:5173"

    @property
    def sqlalchemy_url(self) -> URL:
        if self.db_host:
            return URL.create(
                "mysql+pymysql",
                username=self.db_user,
                password=self.db_password,
                host=self.db_host,
                port=self.db_port,
                database=self.db_name,
                query={"charset": "utf8mb4"},
            )
        return make_url(self.database_url)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
