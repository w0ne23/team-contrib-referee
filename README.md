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
│   │   ├── analyses.py   # 분석 생성·진행률·주간 데이터 API
│   │   ├── github.py     # GitHub API 클라이언트 (ETag 캐시)
│   │   ├── worker.py     # 수집 워커 (MySQL 테이블 작업 큐)
│   │   ├── config.py     # 환경변수 설정 (.env)
│   │   └── db.py         # DB 연결
│   └── requirements.txt
├── frontend/
│   └── src/              # React 화면, Chart.js 주간 활동 차트
├── db/
│   └── schema.sql        # 전체 테이블 정의
├── docker-compose.yml    # 로컬 개발용 MySQL
└── .env.example          # 환경변수 예시
```

## 동작 방식

1. 사용자가 레포 주소를 넣으면 API가 레포 존재 여부를 확인하고, 분석(공유 링크)과 수집 작업을 만든다.
2. 워커가 `sync_jobs` 테이블에서 작업을 `SELECT … FOR UPDATE SKIP LOCKED`로 집어 GitHub에서 데이터를 가져온다.
   GitHub가 통계를 계산 중(202)이거나 호출 한도에 걸리면 시간을 미뤄 다시 대기열에 넣는다.
3. 화면은 1.5초마다 진행률을 확인하다가, 수집이 끝나면 팀원별 주간 활동 차트와 합계 표를 보여 준다.
4. 같은 레포를 10분 안에 다시 분석하면 GitHub를 호출하지 않고 저장된 데이터를 쓴다.

## 로컬 실행

필요한 것: Python 3.12, Node.js 20 이상, Docker

```bash
# 1. 환경변수 파일 만들기 (GITHUB_TOKEN은 선택)
cp .env.example .env

# 2. MySQL 실행 (처음 실행 시 db/schema.sql이 자동 적용됨, 포트 3307)
docker compose up -d

# 3. 백엔드 의존성 설치
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

# 4. API 서버 실행 (터미널 1)
cd backend && ../.venv/bin/uvicorn app.main:app --reload --port 8000

# 5. 수집 워커 실행 (터미널 2)
cd backend && ../.venv/bin/python -m app.worker

# 6. 프론트엔드 실행 (터미널 3) → http://localhost:5173
cd frontend && npm install && npm run dev
```

> `GITHUB_TOKEN`이 비어 있으면 GitHub API를 시간당 60회까지만 쓸 수 있습니다.
> 분석 한 번에 2회 정도 쓰므로 개발에는 충분하지만, 배포 전에는 토큰을 넣어 두세요.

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
