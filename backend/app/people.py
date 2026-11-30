"""팀원 별칭 묶기.

GitHub 계정과 연결되지 않은 커밋(학교 메일 등으로 커밋)은 'email:...' identity로 따로 잡힌다.
분석을 처음 열 때 아래 규칙으로 자동으로 한 사람에 묶고, 사용자가 화면에서 고칠 수 있다.

자동 규칙 (위에서부터)
1. GitHub noreply 이메일(12345+login@users.noreply.github.com) → 그 login
2. 같은 이메일을 쓴 GitHub 계정이 있으면 → 그 계정
3. 커밋 작성자 이름이 GitHub 계정의 이름이나 login과 같으면 → 그 계정
4. 그래도 없으면 같은 이름끼리 묶어 새 팀원으로
"""

import re

from sqlalchemy import text
from sqlalchemy.engine import Connection

_NOREPLY = re.compile(r"^(?:\d+\+)?(?P<login>[^@]+)@users\.noreply\.github\.com$")


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", "", (s or "").lower())


def is_bot(login: str | None) -> bool:
    return bool(login) and login.endswith("[bot]")


def build_contributors(conn: Connection, analysis_id: int, repo_id: int) -> None:
    """분석의 팀원 목록을 자동 규칙으로 새로 만든다 (기존 묶음은 지운다)."""
    conn.execute(text("DELETE FROM contributors WHERE analysis_id = :a"), {"a": analysis_id})
    idents = conn.execute(
        text("SELECT id, identity_key, github_login, git_email, git_name FROM identities WHERE repo_id = :r ORDER BY id"),
        {"r": repo_id},
    ).mappings().all()

    groups: dict[str, dict] = {}   # 그룹 키 → {"name": 표시 이름, "ids": [identity id]}
    by_login, by_email, by_name = {}, {}, {}

    for i in idents:
        if i["github_login"] and not is_bot(i["github_login"]):
            key = f"gh:{i['github_login'].lower()}"
            groups[key] = {"name": i["github_login"], "ids": [i["id"]]}
            by_login[i["github_login"].lower()] = key
            if i["git_email"]:
                by_email[i["git_email"].lower()] = key
            for n in (i["git_name"], i["github_login"]):
                if n:
                    by_name.setdefault(_norm(n), key)

    for i in idents:
        if i["github_login"]:
            continue
        email = (i["git_email"] or "").lower()
        m = _NOREPLY.match(email)
        key = (
            (m and by_login.get(m.group("login").lower()))
            or by_email.get(email)
            or by_name.get(_norm(i["git_name"]))
        )
        if not key:
            key = f"name:{_norm(i['git_name']) or email}"
            groups.setdefault(key, {"name": i["git_name"] or email or "알 수 없음", "ids": []})
            by_name.setdefault(_norm(i["git_name"]), key)
        groups[key]["ids"].append(i["id"])

    for g in groups.values():
        conn.execute(
            text("INSERT INTO contributors (analysis_id, display_name) VALUES (:a, :n)"),
            {"a": analysis_id, "n": g["name"][:100]},
        )
        cid = conn.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()
        conn.execute(
            text("INSERT INTO contributor_identities (contributor_id, identity_id) VALUES (:c, :i)"),
            [{"c": cid, "i": iid} for iid in g["ids"]],
        )


def ensure_contributors(conn: Connection, analysis_id: int, repo_id: int) -> None:
    """팀원 묶음이 없을 때만 만든다. 보통은 워커가 수집을 끝낼 때 이미 만들어 둔다.

    여러 요청이 동시에 들어와도 한 번만 만들도록 분석 행을 잠근다.
    연결이 READ COMMITTED라서, 잠금을 기다린 요청은 먼저 끝난 요청이 만든 묶음을 그대로 본다.
    """
    conn.execute(text("SELECT id FROM analyses WHERE id = :a FOR UPDATE"), {"a": analysis_id})
    has = conn.execute(text("SELECT 1 FROM contributors WHERE analysis_id = :a LIMIT 1"), {"a": analysis_id}).first()
    if not has:
        build_contributors(conn, analysis_id, repo_id)


def list_contributors(conn: Connection, analysis_id: int) -> list[dict]:
    rows = conn.execute(
        text(
            """
            SELECT c.id AS contributor_id, c.display_name,
                   i.id AS identity_id, i.identity_key, i.github_login, i.git_email, i.git_name, i.avatar_url
            FROM contributors c
            JOIN contributor_identities ci ON ci.contributor_id = c.id
            JOIN identities i ON i.id = ci.identity_id
            WHERE c.analysis_id = :a
            ORDER BY c.id, i.id
            """
        ),
        {"a": analysis_id},
    ).mappings().all()
    out: dict[int, dict] = {}
    for r in rows:
        c = out.setdefault(r["contributor_id"], {
            "id": r["contributor_id"], "display_name": r["display_name"], "avatar_url": None, "identities": [],
        })
        c["avatar_url"] = c["avatar_url"] or r["avatar_url"]
        c["identities"].append({
            "id": r["identity_id"],
            "github_login": r["github_login"],
            "git_email": r["git_email"],
            "git_name": r["git_name"],
            "linked": r["github_login"] is not None,
        })
    return list(out.values())


def merge_contributors(conn: Connection, analysis_id: int, source_id: int, target_id: int) -> None:
    """source 팀원의 별칭을 모두 target으로 옮기고 source를 지운다."""
    ok = conn.execute(
        text("SELECT COUNT(*) FROM contributors WHERE analysis_id = :a AND id IN (:s, :t)"),
        {"a": analysis_id, "s": source_id, "t": target_id},
    ).scalar_one()
    if source_id == target_id or ok != 2:
        raise ValueError("같은 분석의 서로 다른 팀원이어야 합니다.")
    conn.execute(
        text("UPDATE contributor_identities SET contributor_id = :t WHERE contributor_id = :s"),
        {"s": source_id, "t": target_id},
    )
    conn.execute(text("DELETE FROM contributors WHERE id = :s"), {"s": source_id})


def delete_contributor(conn: Connection, analysis_id: int, contributor_id: int) -> None:
    """팀원을 이 분석에서 뺀다. 그 팀원의 별칭은 어느 팀원에도 속하지 않게 되어 점수·차트·표에서 모두 제외된다.
    수집한 GitHub 데이터는 그대로라서 '세팅 초기화'(build_contributors)로 되돌릴 수 있다."""
    count = conn.execute(
        text("SELECT COUNT(*) FROM contributors WHERE analysis_id = :a"), {"a": analysis_id}
    ).scalar_one()
    exists = conn.execute(
        text("SELECT 1 FROM contributors WHERE id = :c AND analysis_id = :a"), {"c": contributor_id, "a": analysis_id}
    ).first()
    if not exists:
        raise ValueError("이 분석의 팀원이 아닙니다.")
    if count <= 1:
        raise ValueError("마지막 남은 팀원은 삭제할 수 없습니다.")
    conn.execute(text("DELETE FROM contributors WHERE id = :c"), {"c": contributor_id})


def rename_contributor(conn: Connection, analysis_id: int, contributor_id: int, name: str) -> None:
    conn.execute(
        text("UPDATE contributors SET display_name = :n WHERE id = :c AND analysis_id = :a"),
        {"n": name.strip()[:100], "c": contributor_id, "a": analysis_id},
    )
