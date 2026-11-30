from datetime import date, timedelta

import pytest

from app.scoring import (
    DEFAULT_EXCLUDES, DEFAULT_WEIGHTS, LINE_CAP, MemberInput, compute, effective_lines, is_excluded,
)

START, END = date(2026, 9, 1), date(2026, 12, 15)


def member(i, **kw):
    return MemberInput(id=i, name=f"m{i}", **kw)


def by_id(result):
    return {m.id: m for m in result["members"]}


# ---------------------------------------------------------------- 파일 제외

@pytest.mark.parametrize("path, excluded", [
    ("package-lock.json", True),
    ("frontend/package-lock.json", True),          # 이름만 비교하는 패턴은 어느 폴더든
    ("dist/app.js", True),
    ("frontend/dist/assets/index.js", True),       # 폴더 패턴도 중간 폴더에서 시작 가능
    ("src/lib/jquery.min.js", True),
    ("docs/diagram.png", True),
    ("src/App.jsx", False),
    ("src/distance.py", False),                    # 'dist'로 시작하지만 폴더가 아님
    ("backend/app/build_helper.py", False),
])
def test_default_excludes(path, excluded):
    assert is_excluded(path, DEFAULT_EXCLUDES) is excluded


def test_effective_lines_excludes_and_caps():
    files = [("src/a.py", 30, 10), ("package-lock.json", 5000, 0)]
    assert effective_lines(files, DEFAULT_EXCLUDES) == 40
    assert effective_lines([("src/huge.py", 9000, 0)], DEFAULT_EXCLUDES) == LINE_CAP


# ---------------------------------------------------------------- 점수

def test_equal_team_scores_100():
    d = [START + timedelta(days=7 * i) for i in range(5)]
    members = [member(i, commit_dates=d, code_lines=500, merged_prs=3, reviews=2, issues_opened=1) for i in range(4)]
    r = compute(members, DEFAULT_WEIGHTS, START, END)
    assert all(m.score == 100.0 for m in r["members"])


def test_scores_average_to_100():
    members = [
        member(1, commit_dates=[START] * 3, code_lines=900, merged_prs=5, reviews=1),
        member(2, commit_dates=[START + timedelta(days=8)], code_lines=300, merged_prs=1, reviews=4),
        member(3, commit_dates=[START + timedelta(days=20)], code_lines=0, merged_prs=0, reviews=0, issues_opened=2),
    ]
    r = compute(members, DEFAULT_WEIGHTS, START, END)
    scores = [m.score for m in r["members"]]
    assert sum(scores) / len(scores) == pytest.approx(100, abs=0.2)
    assert r["members"][0].id == 1   # 가장 높은 점수가 맨 앞


def test_double_contribution_is_double_score():
    # 지표 하나만 쓰면, 두 배 기여한 사람은 정확히 두 배 점수
    members = [member(1, code_lines=200), member(2, code_lines=100)]
    r = by_id(compute(members, {"code": 1}, START, END))
    assert r[1].score == pytest.approx(133.3, abs=0.1)
    assert r[2].score == pytest.approx(66.7, abs=0.1)
    assert r[1].score == pytest.approx(2 * r[2].score, abs=0.1)


def test_unused_metric_weight_is_redistributed():
    # PR을 아무도 안 쓰면 PR 가중치는 빠지고, 나머지 지표로만 계산한다
    members = [member(1, code_lines=100), member(2, code_lines=100)]
    r = compute(members, DEFAULT_WEIGHTS, START, END)
    assert "pr" in r["weights_dropped"]
    assert all(m.score == 100.0 for m in r["members"])


def test_review_comments_count_half():
    members = [member(1, reviews=1), member(2, review_comments=2)]
    r = by_id(compute(members, {"review": 1}, START, END))
    assert r[1].values["review"] == r[2].values["review"] == 1.0


def test_no_activity_at_all_gives_no_score():
    r = compute([member(1), member(2)], DEFAULT_WEIGHTS, START, END)
    assert all(m.score is None for m in r["members"])


def test_invalid_weights():
    with pytest.raises(ValueError):
        compute([member(1)], {"code": 0, "pr": 0}, START, END)
    with pytest.raises(ValueError):
        compute([member(1)], {"code": -5, "pr": 10}, START, END)


# ---------------------------------------------------------------- 경고

def test_solo_heavy_flag():
    members = [member(1, code_lines=900), member(2, code_lines=100)]
    r = by_id(compute(members, DEFAULT_WEIGHTS, START, END))
    assert "SOLO_HEAVY" in r[1].flags
    assert "SOLO_HEAVY" not in r[2].flags


def test_deadline_rush_flag():
    rush = [END - timedelta(days=i % 3) for i in range(6)] + [START, START + timedelta(days=10)]
    steady = [START + timedelta(days=7 * i) for i in range(8)]
    r = by_id(compute([member(1, commit_dates=rush), member(2, commit_dates=steady)], DEFAULT_WEIGHTS, START, END))
    assert "DEADLINE_RUSH" in r[1].flags
    assert "DEADLINE_RUSH" not in r[2].flags


def test_inactive_flag():
    one_week = [START]
    steady = [START + timedelta(days=7 * i) for i in range(12)]
    r = by_id(compute([member(1, commit_dates=one_week), member(2, commit_dates=steady)], DEFAULT_WEIGHTS, START, END))
    assert "INACTIVE" in r[1].flags
    assert "INACTIVE" not in r[2].flags


def test_unlinked_flag():
    r = by_id(compute([member(1, unlinked=True, code_lines=1), member(2, code_lines=1)], DEFAULT_WEIGHTS, START, END))
    assert "UNLINKED_EMAIL" in r[1].flags
    assert "UNLINKED_EMAIL" not in r[2].flags


# ---------------------------------------------------------------- 주 수 (활동한 주와 같은 기준: 월요일 시작 달력 주)

from app.scoring import week_count  # noqa: E402


@pytest.mark.parametrize("start, end, weeks", [
    (date(2026, 5, 27), date(2026, 6, 2), 2),    # 수~다음 주 화: 7일이지만 달력상 두 주
    (date(2026, 6, 1), date(2026, 6, 7), 1),     # 월~일: 정확히 한 주
    (date(2026, 6, 7), date(2026, 6, 8), 2),     # 일~월: 이틀이지만 두 주
    (date(2026, 6, 3), date(2026, 6, 3), 1),     # 하루
    (date(2026, 9, 1), date(2026, 12, 15), 16),  # 한 학기
    (date(2026, 12, 28), date(2027, 1, 4), 2),   # 연도가 바뀌는 주
])
def test_week_count_uses_calendar_weeks(start, end, weeks):
    assert week_count(start, end) == weeks


def test_active_weeks_never_exceed_total_weeks():
    # 실제 레포에서 발견: 5/27~6/2 기간에 두 주 모두 커밋 → 활동 2주 / 전체 1주로 나오던 문제
    start, end = date(2026, 5, 27), date(2026, 6, 2)
    m = member(1, commit_dates=[date(2026, 5, 28), date(2026, 6, 1)], code_lines=10)
    r = compute([m, member(2, commit_dates=[start], code_lines=10)], DEFAULT_WEIGHTS, start, end)
    assert r["total_weeks"] == 2
    assert all(x.values["consistency"] <= r["total_weeks"] for x in r["members"])


def test_no_deadline_rush_for_short_period():
    # 실제 레포에서 발견: 7일짜리 과제에서 마지막 3일 커밋이 몰리는 건 정상이라 경고하지 않는다
    start, end = date(2026, 5, 27), date(2026, 6, 2)
    rush = [end - timedelta(days=i % 2) for i in range(6)]
    r = by_id(compute([member(1, commit_dates=rush, code_lines=10), member(2, commit_dates=[start], code_lines=10)],
                      DEFAULT_WEIGHTS, start, end))
    assert "DEADLINE_RUSH" not in r[1].flags
