-- Team Contrib Referee schema (MySQL 8)
-- 로컬: docker-compose가 컨테이너 첫 실행 때 자동으로 적용합니다.
-- RDS:  mysql -h <endpoint> -u <user> -p referee < db/schema.sql

SET NAMES utf8mb4;

-- ---------------------------------------------------------------
-- 레포와 작업 큐
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS repositories (
  id             BIGINT PRIMARY KEY AUTO_INCREMENT,
  owner          VARCHAR(100) NOT NULL,
  name           VARCHAR(100) NOT NULL,
  default_branch VARCHAR(100),
  last_synced_at DATETIME,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_repo (owner, name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- DB 테이블을 큐로 사용: 워커가 SELECT ... FOR UPDATE SKIP LOCKED로 한 건씩 집어 간다.
CREATE TABLE IF NOT EXISTS sync_jobs (
  id         BIGINT PRIMARY KEY AUTO_INCREMENT,
  repo_id    BIGINT NOT NULL,
  stage      ENUM('contributors','commits','commit_details','pulls','reviews','issues','score') NOT NULL,
  status     ENUM('queued','running','done','failed') NOT NULL DEFAULT 'queued',
  progress   INT NOT NULL DEFAULT 0,
  attempts   INT NOT NULL DEFAULT 0,
  run_after  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,  -- 호출 한도 초과/계산 중이면 미뤄서 재시도
  locked_at  DATETIME,
  error      TEXT,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_pick (status, run_after),
  KEY idx_repo (repo_id, stage),
  CONSTRAINT fk_job_repo FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 사용자가 만든 분석 1건 = 공유 링크 1개
CREATE TABLE IF NOT EXISTS analyses (
  id           BIGINT PRIMARY KEY AUTO_INCREMENT,
  repo_id      BIGINT NOT NULL,
  public_slug  CHAR(10) NOT NULL,
  period_start DATE,
  period_end   DATE,
  weights      JSON NOT NULL,   -- {"code":40,"pr":20,"review":15,"consistency":15,"issue":10}
  status       ENUM('pending','ready','failed') NOT NULL DEFAULT 'pending',
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_slug (public_slug),
  CONSTRAINT fk_analysis_repo FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------------------------------------------------------------
-- 사람 묶기: 레포에서 발견된 별칭(identity)을 분석마다 "한 사람"으로 묶는다
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS identities (
  id           BIGINT PRIMARY KEY AUTO_INCREMENT,
  repo_id      BIGINT NOT NULL,
  identity_key VARCHAR(300) NOT NULL,  -- 'gh:<login>' 또는 계정 연결이 안 된 커밋은 'email:<email>'
  github_login VARCHAR(100),
  git_email    VARCHAR(255),
  git_name     VARCHAR(255),
  avatar_url   VARCHAR(500),
  UNIQUE KEY uq_identity (repo_id, identity_key),
  CONSTRAINT fk_identity_repo FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS contributors (
  id           BIGINT PRIMARY KEY AUTO_INCREMENT,
  analysis_id  BIGINT NOT NULL,
  display_name VARCHAR(100) NOT NULL,
  CONSTRAINT fk_contributor_analysis FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS contributor_identities (
  contributor_id BIGINT NOT NULL,
  identity_id    BIGINT NOT NULL,
  PRIMARY KEY (contributor_id, identity_id),
  CONSTRAINT fk_ci_contributor FOREIGN KEY (contributor_id) REFERENCES contributors(id) ON DELETE CASCADE,
  CONSTRAINT fk_ci_identity    FOREIGN KEY (identity_id)    REFERENCES identities(id)   ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------------------------------------------------------------
-- 원본 활동 데이터 (레포 단위로 한 번만 저장, 분석끼리 공유)
-- ---------------------------------------------------------------
-- /stats/contributors 결과: 사람별 주간 커밋/추가/삭제 (빠른 미리보기용)
CREATE TABLE IF NOT EXISTS weekly_stats (
  repo_id     BIGINT NOT NULL,
  identity_id BIGINT NOT NULL,
  week_start  DATE NOT NULL,
  commits     INT NOT NULL DEFAULT 0,
  additions   INT NOT NULL DEFAULT 0,
  deletions   INT NOT NULL DEFAULT 0,
  PRIMARY KEY (repo_id, identity_id, week_start),
  CONSTRAINT fk_ws_repo     FOREIGN KEY (repo_id)     REFERENCES repositories(id) ON DELETE CASCADE,
  CONSTRAINT fk_ws_identity FOREIGN KEY (identity_id) REFERENCES identities(id)   ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS commits (
  repo_id        BIGINT NOT NULL,
  sha            CHAR(40) NOT NULL,
  identity_id    BIGINT NOT NULL,
  committed_at   DATETIME NOT NULL,
  message        VARCHAR(500),
  is_merge       BOOLEAN NOT NULL DEFAULT FALSE,   -- parents가 2개 이상
  additions      INT,                              -- 상세 수집 전엔 NULL
  deletions      INT,
  detail_fetched BOOLEAN NOT NULL DEFAULT FALSE,
  PRIMARY KEY (repo_id, sha),
  KEY idx_commit_time (repo_id, committed_at),
  KEY idx_commit_identity (identity_id),
  CONSTRAINT fk_commit_repo     FOREIGN KEY (repo_id)     REFERENCES repositories(id) ON DELETE CASCADE,
  CONSTRAINT fk_commit_identity FOREIGN KEY (identity_id) REFERENCES identities(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS commit_files (
  id        BIGINT PRIMARY KEY AUTO_INCREMENT,
  repo_id   BIGINT NOT NULL,
  sha       CHAR(40) NOT NULL,
  path      VARCHAR(1000) NOT NULL,
  additions INT NOT NULL DEFAULT 0,
  deletions INT NOT NULL DEFAULT 0,
  KEY idx_cf_commit (repo_id, sha),
  CONSTRAINT fk_cf_commit FOREIGN KEY (repo_id, sha) REFERENCES commits(repo_id, sha) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS pull_requests (
  repo_id       BIGINT NOT NULL,
  number        INT NOT NULL,
  author_login  VARCHAR(100),
  title         VARCHAR(500),
  state         ENUM('open','closed') NOT NULL,
  merged_at     DATETIME,
  additions     INT,
  deletions     INT,
  changed_files INT,
  created_at    DATETIME NOT NULL,
  PRIMARY KEY (repo_id, number),
  CONSTRAINT fk_pr_repo FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS reviews (
  repo_id        BIGINT NOT NULL,
  review_id      BIGINT NOT NULL,
  pr_number      INT NOT NULL,
  reviewer_login VARCHAR(100),
  state          VARCHAR(30),   -- APPROVED, CHANGES_REQUESTED, COMMENTED
  submitted_at   DATETIME,
  PRIMARY KEY (repo_id, review_id),
  KEY idx_review_pr (repo_id, pr_number),
  CONSTRAINT fk_review_repo FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS issues (
  repo_id      BIGINT NOT NULL,
  number       INT NOT NULL,
  author_login VARCHAR(100),
  closed_by    VARCHAR(100),
  title        VARCHAR(500),
  created_at   DATETIME,
  closed_at    DATETIME,
  PRIMARY KEY (repo_id, number),   -- 수집 시 pull_request 키가 있는 항목은 제외
  CONSTRAINT fk_issue_repo FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS comments (
  repo_id      BIGINT NOT NULL,
  comment_id   BIGINT NOT NULL,
  author_login VARCHAR(100),
  kind         ENUM('issue','review_code') NOT NULL,
  created_at   DATETIME,
  PRIMARY KEY (repo_id, comment_id, kind),
  CONSTRAINT fk_comment_repo FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------------------------------------------------------------
-- 규칙, 보정, 결과
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS exclude_rules (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT,
  analysis_id BIGINT NOT NULL,
  pattern     VARCHAR(200) NOT NULL,   -- 예: package-lock.json, dist/**, *.min.js
  CONSTRAINT fk_rule_analysis FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS manual_adjustments (
  id             BIGINT PRIMARY KEY AUTO_INCREMENT,
  analysis_id    BIGINT NOT NULL,
  contributor_id BIGINT,
  kind           ENUM('exclude_commit','non_code_note') NOT NULL,
  commit_sha     CHAR(40),
  note           VARCHAR(500),
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_adj_analysis    FOREIGN KEY (analysis_id)    REFERENCES analyses(id)     ON DELETE CASCADE,
  CONSTRAINT fk_adj_contributor FOREIGN KEY (contributor_id) REFERENCES contributors(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS analysis_results (
  analysis_id    BIGINT NOT NULL,
  contributor_id BIGINT NOT NULL,
  metrics        JSON NOT NULL,   -- {"lines":1203,"merged_prs":7,"reviews":4,"active_weeks":9}
  shares         JSON NOT NULL,   -- 지표별 팀 내 비율
  score          DECIMAL(6,2) NOT NULL,   -- 팀 평균 = 100
  flags          JSON,            -- ["DEADLINE_RUSH","SOLO_HEAVY"]
  computed_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (analysis_id, contributor_id),
  CONSTRAINT fk_result_analysis    FOREIGN KEY (analysis_id)    REFERENCES analyses(id)     ON DELETE CASCADE,
  CONSTRAINT fk_result_contributor FOREIGN KEY (contributor_id) REFERENCES contributors(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- GitHub 조건부 요청(ETag) 캐시: 바뀌지 않은 응답은 304로 받아 호출 한도를 아낀다
CREATE TABLE IF NOT EXISTS http_cache (
  url_hash   CHAR(64) PRIMARY KEY,   -- sha256(url)
  url        VARCHAR(1000) NOT NULL,
  etag       VARCHAR(200),
  body       MEDIUMTEXT,
  fetched_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
