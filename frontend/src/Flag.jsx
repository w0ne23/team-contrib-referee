export const FLAGS = {
  DEADLINE_RUSH: { label: '마감 직전 몰아치기', desc: '커밋의 절반 이상이 기간 마지막 3일에 몰려 있음', level: 'warn' },
  SOLO_HEAVY: { label: '코드 쏠림', desc: '팀 코드의 70% 이상을 혼자 작성', level: 'warn' },
  INACTIVE: { label: '활동 적음', desc: '커밋이 있는 주가 전체의 20% 미만', level: 'warn' },
  UNLINKED_EMAIL: { label: '이메일 커밋 포함', desc: 'GitHub 계정과 연결되지 않은 이메일 커밋을 묶었음. 팀원 묶기 탭에서 확인하세요', level: 'info' },
}

export const WARN_FLAGS = Object.keys(FLAGS).filter((k) => FLAGS[k].level === 'warn')

/** 색만으로 구분하지 않도록 아이콘 + 글자를 함께 쓴다 */
export default function Flag({ code }) {
  const f = FLAGS[code] ?? { label: code, desc: '', level: 'info' }
  return (
    <span className={`flag flag-${f.level}`} title={f.desc}>
      <span aria-hidden="true">{f.level === 'warn' ? '⚠' : 'ℹ'}</span> {f.label}
    </span>
  )
}
