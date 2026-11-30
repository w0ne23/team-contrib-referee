const COLUMNS = [
  { key: 'commits', label: '커밋', hint: '병합 커밋 제외' },
  { key: 'lines', label: '변경 줄', hint: '추가 + 삭제' },
  { key: 'prs_merged', label: '병합된 PR' },
  { key: 'prs_opened', label: '연 PR' },
  { key: 'reviews', label: '리뷰', hint: '남의 PR에 남긴 리뷰' },
  { key: 'review_comments', label: '코드 코멘트' },
  { key: 'issues_opened', label: '연 이슈' },
  { key: 'issues_closed', label: '닫은 이슈' },
  { key: 'comments', label: '대화 코멘트' },
  { key: 'active_weeks', label: '활동한 주', hint: '커밋이 있는 주' },
]

export default function ActivityTable({ activity }) {
  const { members, coverage } = activity
  const missing = coverage.commits_total - coverage.commits_with_lines

  return (
    <section className="block">
      <h2 className="chart-title">팀원별 활동 요약</h2>
      <div className="table-scroll">
        <table className="summary">
          <caption>기본 브랜치 전체 기간 기준 · 묶은 팀원 단위</caption>
          <thead>
            <tr>
              <th scope="col">팀원</th>
              {COLUMNS.map((c) => (
                <th key={c.key} scope="col" className="num" title={c.hint}>{c.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {members.map((m) => (
              <tr key={m.id}>
                <th scope="row">
                  {m.avatar_url && <img src={`${m.avatar_url}&s=48`} alt="" className="avatar" />}
                  {m.display_name}
                  {m.unlinked && <span className="tag" title="GitHub 계정과 연결되지 않은 이메일 커밋이 포함됨">이메일</span>}
                </th>
                {COLUMNS.map((c) => (
                  <td key={c.key} className="num">{m.metrics[c.key].toLocaleString()}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {missing > 0 && (
        <p className="muted small note">
          커밋 {coverage.commits_total.toLocaleString()}개 중 {missing.toLocaleString()}개는 변경 줄 수를 가져오지 못했습니다.
        </p>
      )}
    </section>
  )
}
