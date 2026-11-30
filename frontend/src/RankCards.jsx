import Flag from './Flag.jsx'

function Avatar({ member, size }) {
  if (member.avatar_url) {
    return <img className="rank-avatar" src={`${member.avatar_url}&s=${size * 2}`} alt="" width={size} height={size} />
  }
  // GitHub 프로필이 없는 팀원(데모 데이터, 이메일만 있는 팀원)은 이름 첫 글자
  return (
    <span className="rank-avatar rank-initial" style={{ width: size, height: size }} aria-hidden="true">
      {[...member.display_name][0]?.toUpperCase()}
    </span>
  )
}

/** 동점이면 같은 순위 (1, 2, 2, 4 …) */
function ranks(members) {
  return members.map((m, i) => {
    const first = members.findIndex((x) => x.score === m.score)
    return first === -1 ? i + 1 : first + 1
  })
}

export default function RankCards({ score }) {
  const members = score.members.filter((m) => m.score != null)
  const r = ranks(members)

  return (
    <section aria-label="기여도 순위">
      <ol className="rank-cards">
        {members.map((m, i) => {
          const diff = m.score - 100
          return (
            <li key={m.id} className={r[i] === 1 ? 'rank-card top' : 'rank-card'}>
              <span className="rank-badge">{r[i]}위</span>
              <Avatar member={m} size={r[i] === 1 ? 88 : 72} />
              <h3 className="rank-name">{m.display_name}</h3>
              <p className="rank-score">
                <span className="rank-score-num">{m.score.toFixed(1)}</span>
                <span className="rank-score-unit">점</span>
              </p>
              <p className="rank-diff">
                팀 평균보다 {diff >= 0 ? '+' : '−'}{Math.abs(diff).toFixed(1)}
              </p>
              {m.flags.length > 0 && (
                <div className="rank-flags">{m.flags.map((f) => <Flag key={f} code={f} />)}</div>
              )}
            </li>
          )
        })}
      </ol>
    </section>
  )
}
