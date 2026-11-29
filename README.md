# team-contrib-referee
GitHub 활동 기반 팀플 기여도 판정 웹앱

팀 프로젝트 GitHub 레포 URL을 넣으면 커밋, PR, 리뷰, 이슈, 활동의 꾸준함을 종합해
팀원별 기여도를 보여 줍니다. 점수는 **팀 평균 = 100** 기준이며, 지표별 가중치는 사용자가 조절할 수 있습니다.
결과는 참고 지표일 뿐이고, 최종 판단은 사람이 합니다.

## 기술 스택

| 영역 | 사용 기술 |
|---|---|
| 백엔드 | Python 3.12, FastAPI, SQLAlchemy |
| 수집 워커 | 같은 코드베이스의 별도 프로세스, MySQL 테이블을 작업 큐로 사용 |
| DB | MySQL 8 (로컬: Docker, 배포: Amazon RDS) |
| 프론트엔드 | React (Vite), Chart.js |
| 인프라 | AWS VPC `10.10.0.0/16`, ALB, EC2, RDS |

## 폴더 구조

```
.
├── backend/
│   ├── app/
│   │   ├── main.py       # FastAPI 앱, /api/health
│   │   ├── config.py     # 환경변수 설정 (.env)
│   │   └── db.py         # DB 연결
│   └── requirements.txt
├── db/
│   └── schema.sql        # 전체 테이블 정의
├── docker-compose.yml    # 로컬 개발용 MySQL
└── .env.example          # 환경변수 예시
```

## 로컬 실행

필요한 것: Python 3.12, Docker

```bash
# 1. 환경변수 파일 만들기 (GITHUB_TOKEN은 선택)
cp .env.example .env

# 2. MySQL 실행 (처음 실행 시 db/schema.sql이 자동 적용됨, 포트 3307)
docker compose up -d

# 3. 백엔드 의존성 설치
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

# 4. API 서버 실행
cd backend && ../.venv/bin/uvicorn app.main:app --reload --port 8000
```

동작 확인:

```bash
curl localhost:8000/api/health
# {"status":"ok","db":"ok"}
```

API 문서는 서버 실행 후 http://localhost:8000/docs 에서 볼 수 있습니다.

> 스키마를 바꾼 뒤 DB를 처음부터 다시 만들려면 `docker compose down && rm -rf .mysql-data && docker compose up -d`

## 배포 구성 (예정)

| 서브넷 | CIDR | 배치 |
|---|---|---|
| public-a / public-c | 10.10.1.0/24, 10.10.2.0/24 | ALB, NAT Gateway |
| app-a / app-c | 10.10.11.0/24, 10.10.12.0/24 | 웹 EC2 × 2, 워커 EC2 |
| db-a / db-c | 10.10.21.0/24, 10.10.22.0/24 | RDS MySQL |

보안그룹은 `ALB → 웹(80) → RDS(3306)` 순서로만 열고, 서버 접속은 SSH 대신 SSM Session Manager를 사용합니다.
