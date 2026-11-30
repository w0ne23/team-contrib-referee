"""기여도 점수 계산. DB·GitHub와 분리된 순수 함수라서 단위 테스트로 검증한다.

점수 = 팀원 수 × 100 × Σ(가중치 × 그 지표에서 내 몫) / Σ(가중치)
→ 모두 똑같이 기여하면 전원 100점(팀 평균), 두 배 기여하면 200점.

지표
- code        커밋별 유효 변경 줄(제외 파일 뺀 추가+삭제)의 합. 커밋 하나는 최대 LINE_CAP줄까지만 인정
- pr          병합된 PR 수
- review      남의 PR에 남긴 리뷰 수 + 코드 코멘트 × 0.5
- consistency 커밋이 있는 주의 수
- issue       연 이슈 + 닫은 이슈
팀 전체가 0인 지표는 가중치에서 빼고 나머지로 다시 나눈다 (예: PR을 안 쓰는 팀).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from fnmatch import fnmatch

METRICS = ["code", "pr", "review", "consistency", "issue"]
DEFAULT_WEIGHTS = {"code": 40, "pr": 20, "review": 15, "consistency": 15, "issue": 10}
LINE_CAP = 500
REVIEW_COMMENT_WEIGHT = 0.5

DEFAULT_EXCLUDES = [
    # 의존성 잠금 파일
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock",
    "Cargo.lock", "go.sum", "composer.lock", "Gemfile.lock",
    # 빌드 결과물, 설치된 라이브러리
    "node_modules/**", "dist/**", "build/**", "out/**", ".next/**", "target/**", "vendor/**", "__pycache__/**",
    # 압축·생성 파일
    "*.min.js", "*.min.css", "*.map",
    # 바이너리, 노트북 출력
    "*.png", "*.jpg", "*.jpeg", "*.gif", "*.svg", "*.ico", "*.pdf", "*.zip", "*.ipynb",
]

# 경고 기준
SOLO_SHARE = 0.7            # 한 사람의 코드 몫이 70% 이상
RUSH_DAYS = 3               # 마감(기간 끝) 직전 3일
RUSH_SHARE = 0.5            # 그 사람 커밋의 50% 이상이 마감 직전
RUSH_MIN_COMMITS = 4
RUSH_MIN_PERIOD_DAYS = 14   # 일주일짜리 과제는 마지막 3일에 몰리는 게 자연스러우므로 판단하지 않음
INACTIVE_SHARE = 0.2        # 활동한 주가 전체의 20% 미만


def is_excluded(path: str, patterns: list[str]) -> bool:
    """패턴에 '/'가 없으면 파일 이름만 비교, 있으면 경로의 어느 폴더에서 시작해도 맞으면 제외.
    예) 'dist/**'는 dist/a.js와 frontend/dist/a.js를 모두 제외한다."""
    name = path.rsplit("/", 1)[-1]
    parts = path.split("/")
    for p in patterns:
        if "/" not in p:
            if fnmatch(name, p):
                return True
        elif any(fnmatch("/".join(parts[i:]), p) for i in range(len(parts))):
            return True
    return False


def effective_lines(files: list[tuple[str, int, int]], patterns: list[str]) -> int:
    """커밋 하나의 유효 변경 줄 수 (제외 파일 빼고, 상한 적용)."""
    total = sum(a + d for path, a, d in files if not is_excluded(path, patterns))
    return min(total, LINE_CAP)


@dataclass
class MemberInput:
    id: int
    name: str
    commit_dates: list[date] = field(default_factory=list)   # 병합 커밋 제외, 기간 안
    code_lines: int = 0
    merged_prs: int = 0
    reviews: int = 0
    review_comments: int = 0
    issues_opened: int = 0
    issues_closed: int = 0
    unlinked: bool = False


@dataclass
class MemberScore:
    id: int
    name: str
    score: float | None
    values: dict[str, float]
    shares: dict[str, float]
    flags: list[str]


def week_count(start: date, end: date) -> int:
    """기간이 걸친 달력 주(월요일 시작)의 수. '활동한 주'와 같은 기준이어야
    활동한 주가 전체 주보다 많아지는 일이 없다. 예) 수~다음 주 화는 7일이지만 2주."""
    first_monday = start - timedelta(days=start.weekday())
    last_monday = end - timedelta(days=end.weekday())
    return max(1, (last_monday - first_monday).days // 7 + 1)


def normalize_weights(weights: dict) -> dict[str, float]:
    w = {m: float(weights.get(m, 0)) for m in METRICS}
    if any(v < 0 for v in w.values()):
        raise ValueError("가중치는 0 이상이어야 합니다.")
    if sum(w.values()) <= 0:
        raise ValueError("가중치 합이 0보다 커야 합니다.")
    return w


def compute(members: list[MemberInput], weights: dict, start: date, end: date) -> dict:
    """팀원별 점수와 경고를 계산한다. start/end는 분석 기간(포함)."""
    w = normalize_weights(weights)
    n = len(members)
    total_weeks = week_count(start, end)

    values: dict[int, dict[str, float]] = {}
    for m in members:
        weeks = {d.isocalendar()[:2] for d in m.commit_dates}
        values[m.id] = {
            "code": float(m.code_lines),
            "pr": float(m.merged_prs),
            "review": m.reviews + REVIEW_COMMENT_WEIGHT * m.review_comments,
            "consistency": float(len(weeks)),
            "issue": float(m.issues_opened + m.issues_closed),
        }

    team = {k: sum(v[k] for v in values.values()) for k in METRICS}
    used = {k: w[k] for k in METRICS if w[k] > 0 and team[k] > 0}   # 팀 전체가 0인 지표는 제외
    used_sum = sum(used.values())

    results = []
    for m in members:
        v = values[m.id]
        shares = {k: (v[k] / team[k] if team[k] else 0.0) for k in METRICS}
        score = None
        if used_sum > 0:
            score = round(n * 100 * sum(used[k] * shares[k] for k in used) / used_sum, 1)

        flags = []
        if m.unlinked:
            flags.append("UNLINKED_EMAIL")
        if n >= 2 and team["code"] > 0 and shares["code"] >= SOLO_SHARE:
            flags.append("SOLO_HEAVY")
        if len(m.commit_dates) >= RUSH_MIN_COMMITS and (end - start).days + 1 >= RUSH_MIN_PERIOD_DAYS:
            rush_from = end - timedelta(days=RUSH_DAYS - 1)
            rushed = sum(1 for d in m.commit_dates if d >= rush_from)
            if rushed / len(m.commit_dates) >= RUSH_SHARE:
                flags.append("DEADLINE_RUSH")
        if n >= 2 and total_weeks >= 4 and v["consistency"] / total_weeks < INACTIVE_SHARE:
            flags.append("INACTIVE")

        results.append(MemberScore(m.id, m.name, score, v, shares, flags))

    results.sort(key=lambda r: (r.score is None, -(r.score or 0)))
    return {
        "members": results,
        "weights_used": used,
        "weights_dropped": [k for k in METRICS if w[k] > 0 and k not in used],
        "total_weeks": total_weeks,
    }
