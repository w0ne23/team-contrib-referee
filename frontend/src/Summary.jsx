const sum = (xs) => xs.reduce((a, b) => a + b, 0)

/** 활동 요약 탭 맨 위 숫자 타일 */
export function SummaryTiles({ score, activity }) {
  const commits = sum(activity.members.map((m) => m.metrics.commits))
  const mergedPrs = sum(activity.members.map((m) => m.metrics.prs_merged))

  const tiles = [
    { label: '분석 기간', value: `${score.period.weeks}주`, sub: `${score.period.start} ~ ${score.period.end}` },
    { label: '팀원', value: `${score.members.length}명` },
    { label: '커밋', value: commits.toLocaleString(), sub: '병합 커밋 제외' },
    { label: '병합된 PR', value: mergedPrs.toLocaleString() },
  ]

  return (
    <ul className="tiles" aria-label="활동 합계">
      {tiles.map((t) => (
        <li key={t.label}>
          <span className="tile-label">{t.label}</span>
          <span className="tile-value">{t.value}</span>
          {t.sub && <span className="tile-sub">{t.sub}</span>}
        </li>
      ))}
    </ul>
  )
}
