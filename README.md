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
│   │   ├── analyses.py   # 분석·주간 활동·팀원 묶기·활동 요약 API
│   │   ├── github.py     # GitHub API 클라이언트 (ETag 캐시, 페이지 넘김)
│   │   ├── worker.py     # 수집 워커 (MySQL 테이블 작업 큐)
│   │   ├── collectors.py # 수집 단계별 구현 (6단계 파이프라인)
│   │   ├── people.py     # 팀원 별칭 자동 묶기·합치기
│   │   ├── scoring.py    # 기여도 점수 계산 (순수 함수)
│   │   ├── config.py     # 환경변수 설정 (.env)
│   │   └── db.py         # DB 연결
│   ├── tests/            # 점수 계산 단위 테스트 (pytest)
│   ├── scripts/
│   │   └── seed_demo.py  # 4인 팀 데모 데이터 생성
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   └── src/              # React 화면, Chart.js 주간 활동 차트
├── db/
│   └── schema.sql        # 전체 테이블 정의
├── docker-compose.yml    # 로컬 개발용 MySQL
└── .env.example          # 환경변수 예시
```

## 동작 방식

1. 사용자가 레포 주소를 넣으면 API가 레포 존재 여부를 확인하고, 분석(공유 링크)과 첫 수집 작업을 만든다.
2. 워커가 `sync_jobs` 테이블에서 작업을 `SELECT … FOR UPDATE SKIP LOCKED`로 집어 처리하고, 한 단계가 끝나면 다음 단계를 넣는다.

   | 단계 | 가져오는 것 | GitHub 호출 수 |
   |---|---|---|
   | 1. 주간 통계 | 사람별 주간 커밋·추가·삭제 (빠른 미리보기) | 1 |
   | 2. 커밋 목록 | 작성자, 시각, 메시지, 병합 여부 | 커밋 100개당 1 |
   | 3. 커밋별 변경 줄 수 | 병합 커밋을 뺀 커밋의 줄 수, 파일별 변경 | **커밋 1개당 1** |
   | 4. PR | 작성자, 병합 여부 | PR 100개당 1 |
   | 5. 리뷰 | PR별 리뷰, 코드 코멘트 | PR 1개당 1 |
   | 6. 이슈와 코멘트 | 이슈(PR 제외), 대화 코멘트 | 100개당 1 |

   GitHub가 통계를 계산 중(202)이거나 호출 한도에 걸리면 시간을 미뤄 다시 대기열에 넣는다.
   3단계는 커밋마다 완료 표시를 남기므로 중간에 멈춰도 이어서 받는다.
3. 마지막 단계가 끝나면 팀원 별칭을 자동으로 묶는다. 학교 메일처럼 GitHub 계정과 연결되지 않은 커밋은
   noreply 이메일 → 같은 이메일 → 같은 이름 순서로 GitHub 계정에 붙이고, 남는 것은 화면에서 직접 합칠 수 있다.
4. 화면은 1.5초마다 진행률을 확인한다. 1단계가 끝나면 주간 차트를 먼저 보여 주고, 전체가 끝나면 활동 요약과 팀원 묶기를 보여 준다.
5. 같은 레포를 10분 안에 다시 분석하면 GitHub를 호출하지 않고 저장된 데이터를 쓴다.

## 기여도 점수

점수는 **팀 평균 = 100**이 되도록 맞춥니다. 모두 똑같이 기여하면 전원 100점, 두 배 기여하면 200점입니다.

```
점수 = 팀원 수 × 100 × Σ(가중치 × 그 지표에서 내 몫) / Σ(가중치)
```

| 지표 | 계산 | 기본 가중치 |
|---|---|---|
| 코드 | 제외 파일을 뺀 변경 줄(추가+삭제). 커밋 하나는 최대 500줄까지만 인정 | 40 |
| PR | 병합된 PR 수 | 20 |
| 리뷰 | 남의 PR에 남긴 리뷰 + 코드 코멘트 × 0.5 | 15 |
| 꾸준함 | 커밋이 있는 주의 수 | 15 |
| 이슈 | 연 이슈 + 닫은 이슈 | 10 |

- 병합 커밋은 세지 않고, `package-lock.json`, `dist/**`, 이미지 등은 기본으로 코드 줄 수에서 뺍니다.
- 팀 전체가 0인 지표(예: PR을 쓰지 않는 팀)는 가중치에서 빼고 나머지로 계산합니다.
- 가중치, 분석 기간, 제외 파일은 화면의 **기준 설정**에서 바꿀 수 있습니다.
- 점수와 함께 확인할 점을 표시합니다: 마감 직전 몰아치기, 코드 쏠림(70% 이상), 활동 적음(활동 주 20% 미만), 이메일 커밋 포함.

결과는 참고 지표이며 최종 판단은 팀이 합니다.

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
> 커밋 1개당 1회를 쓰므로 커밋이 수십 개만 돼도 한도에 걸립니다. 토큰을 넣으면 시간당 5,000회입니다.
> 토큰은 GitHub → Settings → Developer settings → Fine-grained tokens에서 "Public repositories (read-only)"로 만드세요.

동작 확인:

```bash
curl localhost:8000/api/health
# {"status":"ok","db":"ok"}
```

API 문서는 서버 실행 후 http://localhost:8000/docs 에서 볼 수 있습니다.

### 데모 데이터와 테스트

```bash
# 4인 팀 데모 분석 만들기 (GitHub 호출 없음) → http://localhost:5173/r/demoteam01
cd backend && ../.venv/bin/python -m scripts.seed_demo

# 점수 계산 단위 테스트
.venv/bin/pip install -r backend/requirements-dev.txt
cd backend && ../.venv/bin/pytest
```

> 스키마를 바꾼 뒤 DB를 처음부터 다시 만들려면 `docker compose down && rm -rf .mysql-data && docker compose up -d`

## 배포

AWS 콘솔에서 따라 하는 단계별 가이드: **[deploy/DEPLOY.md](deploy/DEPLOY.md)**

```
deploy/
├── DEPLOY.md               # 콘솔 작업 순서, 정리 방법, 문제 해결
├── user-data/web.sh        # 웹 EC2 사용자 데이터 (첫 부팅 시 자동 설치)
├── user-data/worker.sh     # 워커 EC2 사용자 데이터
├── scripts/install.sh      # 패키지·빌드·Nginx·systemd 설치 (다시 실행해도 안전)
├── scripts/load-env.sh     # SSM Parameter Store → /etc/team-contrib-referee/env
├── scripts/update.sh       # 새 코드 반영
├── nginx/nginx.conf        # 정적 파일 + /api 프록시 + SPA 새로고침 처리
└── systemd/                # referee-env, referee-api, referee-worker 서비스
```

배포 환경에서는 `DATABASE_URL` 대신 `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`을 Parameter Store에 두고,
서버가 부팅할 때 읽어 옵니다. 비밀값은 코드나 사용자 데이터에 들어가지 않습니다.

### 배포 구성

| 서브넷 | CIDR | 배치 |
|---|---|---|
| public-a / public-c | 10.10.1.0/24, 10.10.2.0/24 | ALB, NAT Gateway |
| app-a / app-c | 10.10.11.0/24, 10.10.12.0/24 | 웹 EC2 × 2, 워커 EC2 |
| db-a / db-c | 10.10.21.0/24, 10.10.22.0/24 | RDS MySQL |

보안그룹은 `ALB → 웹(80) → RDS(3306)` 순서로만 열고, 서버 접속은 SSH 대신 SSM Session Manager를 사용합니다.
