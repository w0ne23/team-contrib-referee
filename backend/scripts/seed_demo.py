"""데모 데이터 만들기: 4인 팀의 한 학기 프로젝트 (GitHub 호출 없음)

실행:  cd backend && ../.venv/bin/python -m scripts.seed_demo
결과:  http://localhost:5173/r/demoteam01

화면 확인, 발표 리허설, GitHub가 응답하지 않을 때의 대비용. 다시 실행하면 데모 데이터를 지우고 새로 만든다.
팀원 성향을 일부러 다르게 만들었다.
- 김민준  꾸준히 커밋, PR 많이 병합 (팀장 스타일)
- 이서연  코드는 적지만 리뷰와 이슈 관리를 많이 함. 노트북에서 학교 메일로 커밋한 기록이 섞여 있음
- 박지훈  평소엔 조용하다가 마감 직전에 몰아서 커밋
- 최유나  초반 2주만 활동. package-lock.json이 섞인 큰 커밋 포함
"""

import json
import random
from datetime import datetime, timedelta

from sqlalchemy import text

from app import people
from app.db import engine
from app.scoring import DEFAULT_EXCLUDES, DEFAULT_WEIGHTS

SLUG = "demoteam01"
OWNER, NAME = "demo", "semester-project"
START = datetime(2026, 9, 1, 10, 0)
END = datetime(2026, 12, 12, 23, 0)

MEMBERS = {
    "minjun-kim": {"name": "김민준", "email": "minjun@gmail.com"},
    "seoyeon-lee": {"name": "이서연", "email": "seoyeon@gmail.com"},
    "jihun-park": {"name": "박지훈", "email": "jihun@gmail.com"},
    "yuna-choi": {"name": "최유나", "email": "yuna@gmail.com"},
}
UNLINKED = {"key": "email:seoyeon.lee@school.ac.kr", "email": "seoyeon.lee@school.ac.kr", "name": "이서연"}

FILES = ["backend/app/main.py", "backend/app/models.py", "backend/app/routes.py", "frontend/src/App.jsx",
         "frontend/src/pages/Home.jsx", "frontend/src/components/Card.jsx", "README.md", "docs/api.md",
         "frontend/src/styles.css", "backend/tests/test_routes.py"]

rnd = random.Random(42)


def day(n: int, hour: int = 14) -> datetime:
    return min(START + timedelta(days=n, hours=hour - 10, minutes=rnd.randint(0, 59)), END - timedelta(days=4))


def plan_commits() -> list[dict]:
    """(작성자 키, 시각, 파일 변경 목록)"""
    out = []
    span = (END - START).days

    def add(who, when, files):
        out.append({"who": who, "at": when, "files": files})

    def edits(n, lo=5, hi=80):
        return [(rnd.choice(FILES), rnd.randint(lo, hi), rnd.randint(0, hi // 3)) for _ in range(n)]

    # 김민준: 매주 2~4개
    for d in range(0, span, 7):
        for _ in range(rnd.randint(2, 4)):
            add("minjun-kim", day(d + rnd.randint(0, 6)), edits(rnd.randint(1, 3)))
    # 이서연: 2주에 1~2개 (일부는 학교 메일)
    for d in range(3, span, 14):
        for _ in range(rnd.randint(1, 2)):
            add(rnd.choice(["seoyeon-lee", "unlinked"]), day(d + rnd.randint(0, 6)), edits(1, 5, 40))
    # 박지훈: 초반 조금, 마감 3일 전부터 몰아서
    for d in (10, 40):
        add("jihun-park", day(d), edits(1))
    for i in range(14):
        add("jihun-park", END - timedelta(days=i % 3, hours=rnd.randint(1, 10)), edits(rnd.randint(1, 3), 20, 120))
    # 최유나: 초반 2주만, lock 파일 섞인 커밋 포함
    add("yuna-choi", day(1), [("frontend/package-lock.json", 8400, 0), ("frontend/package.json", 25, 0)])
    for d in range(2, 14, 3):
        add("yuna-choi", day(d), edits(rnd.randint(1, 2)))
    return out


def main() -> None:
    with engine.begin() as conn:
        old = conn.execute(text("SELECT id FROM repositories WHERE owner = :o AND name = :n"), {"o": OWNER, "n": NAME}).scalar()
        if old:
            conn.execute(text("DELETE FROM commits WHERE repo_id = :r"), {"r": old})   # FK 순서 때문에 먼저
            conn.execute(text("DELETE FROM repositories WHERE id = :r"), {"r": old})

        conn.execute(
            text("INSERT INTO repositories (owner, name, default_branch, last_synced_at) VALUES (:o, :n, 'main', NOW())"),
            {"o": OWNER, "n": NAME},
        )
        repo_id = conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()

        ident = {}
        for login, info in MEMBERS.items():
            conn.execute(
                text(
                    """
                    INSERT INTO identities (repo_id, identity_key, github_login, git_email, git_name, avatar_url)
                    VALUES (:r, :k, :l, :e, :n, NULL)
                    """
                ),
                {"r": repo_id, "k": f"gh:{login}", "l": login, "e": info["email"], "n": info["name"]},
            )
            ident[login] = conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()
        conn.execute(
            text("INSERT INTO identities (repo_id, identity_key, git_email, git_name) VALUES (:r, :k, :e, :n)"),
            {"r": repo_id, "k": UNLINKED["key"], "e": UNLINKED["email"], "n": UNLINKED["name"]},
        )
        ident["unlinked"] = conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()

        # 커밋, 파일, 주간 통계
        weekly = {}
        for n, c in enumerate(plan_commits()):
            sha = f"{n:040x}"
            adds = sum(f[1] for f in c["files"])
            dels = sum(f[2] for f in c["files"])
            conn.execute(
                text(
                    """
                    INSERT INTO commits (repo_id, sha, identity_id, committed_at, message, is_merge, additions, deletions, detail_fetched)
                    VALUES (:r, :s, :i, :at, :m, FALSE, :a, :d, TRUE)
                    """
                ),
                {"r": repo_id, "s": sha, "i": ident[c["who"]], "at": c["at"], "m": f"demo commit {n}", "a": adds, "d": dels},
            )
            conn.execute(
                text("INSERT INTO commit_files (repo_id, sha, path, additions, deletions) VALUES (:r, :s, :p, :a, :d)"),
                [{"r": repo_id, "s": sha, "p": p, "a": a, "d": d} for p, a, d in c["files"]],
            )
            if c["who"] != "unlinked":   # GitHub 주간 통계는 계정과 연결된 커밋만 센다
                week = (c["at"] - timedelta(days=(c["at"].weekday() + 1) % 7)).date()
                w = weekly.setdefault((ident[c["who"]], week), [0, 0, 0])
                w[0] += 1
                w[1] += adds
                w[2] += dels
        conn.execute(
            text(
                """
                INSERT INTO weekly_stats (repo_id, identity_id, week_start, commits, additions, deletions)
                VALUES (:r, :i, :w, :c, :a, :d)
                """
            ),
            [{"r": repo_id, "i": i, "w": w, "c": v[0], "a": v[1], "d": v[2]} for (i, w), v in weekly.items()],
        )

        # PR과 리뷰: 작성 비율 민준 > 지훈 > 서연·유나, 리뷰는 서연이 가장 많이
        authors = ["minjun-kim"] * 9 + ["jihun-park"] * 4 + ["seoyeon-lee"] * 2 + ["yuna-choi"] * 2
        rnd.shuffle(authors)
        review_id = 1
        for num, author in enumerate(authors, 1):
            created = day(rnd.randint(0, (END - START).days - 3))
            if author == "yuna-choi":
                created = day(rnd.randint(1, 12))
            merged = created + timedelta(days=rnd.randint(0, 2))
            conn.execute(
                text(
                    """
                    INSERT INTO pull_requests (repo_id, number, author_login, title, state, merged_at, created_at)
                    VALUES (:r, :n, :a, :t, 'closed', :m, :c)
                    """
                ),
                {"r": repo_id, "n": num, "a": author, "t": f"demo PR {num}", "m": min(merged, END), "c": created},
            )
            reviewers = [r for r in ["seoyeon-lee", "seoyeon-lee", "minjun-kim", "jihun-park"] if r != author]
            for reviewer in set(rnd.sample(reviewers, k=min(2, len(reviewers)))):
                conn.execute(
                    text(
                        """
                        INSERT INTO reviews (repo_id, review_id, pr_number, reviewer_login, state, submitted_at)
                        VALUES (:r, :id, :n, :l, 'APPROVED', :at)
                        """
                    ),
                    {"r": repo_id, "id": review_id, "n": num, "l": reviewer, "at": merged},
                )
                review_id += 1

        # 이슈와 코멘트: 서연이 이슈 관리 담당
        for num in range(100, 112):
            opener = rnd.choice(["seoyeon-lee"] * 3 + ["minjun-kim"])
            created = day(rnd.randint(0, 90))
            conn.execute(
                text(
                    """
                    INSERT INTO issues (repo_id, number, author_login, closed_by, title, created_at, closed_at)
                    VALUES (:r, :n, :a, :c, :t, :ca, :cl)
                    """
                ),
                {"r": repo_id, "n": num, "a": opener, "c": "seoyeon-lee", "t": f"demo issue {num}",
                 "ca": created, "cl": created + timedelta(days=rnd.randint(1, 7))},
            )
        for cid in range(1, 25):
            who = rnd.choice(["seoyeon-lee", "seoyeon-lee", "minjun-kim", "jihun-park"])
            conn.execute(
                text("INSERT INTO comments (repo_id, comment_id, author_login, kind, created_at) VALUES (:r, :i, :a, :k, :at)"),
                {"r": repo_id, "i": cid, "a": who, "k": rnd.choice(["issue", "review_code"]), "at": day(rnd.randint(0, 95))},
            )

        # 분석
        conn.execute(
            text("INSERT INTO analyses (repo_id, public_slug, weights, status) VALUES (:r, :s, :w, 'ready')"),
            {"r": repo_id, "s": SLUG, "w": json.dumps(DEFAULT_WEIGHTS)},
        )
        analysis_id = conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()
        conn.execute(
            text("INSERT INTO exclude_rules (analysis_id, pattern) VALUES (:a, :p)"),
            [{"a": analysis_id, "p": p} for p in DEFAULT_EXCLUDES],
        )
        people.build_contributors(conn, analysis_id, repo_id)
        # GitHub login 대신 한국어 이름으로 표시
        for login, info in MEMBERS.items():
            conn.execute(
                text(
                    """
                    UPDATE contributors c JOIN contributor_identities ci ON ci.contributor_id = c.id
                    SET c.display_name = :n WHERE c.analysis_id = :a AND ci.identity_id = :i
                    """
                ),
                {"n": info["name"], "a": analysis_id, "i": ident[login]},
            )

    print(f"데모 데이터 생성 완료: http://localhost:5173/r/{SLUG}")


if __name__ == "__main__":
    main()
