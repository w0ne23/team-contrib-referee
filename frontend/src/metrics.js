import { SERIES } from './palette.js'

// 지표 순서 = 누적 막대의 쌓는 순서 = 색 슬롯 순서 (색각 이상 검증을 통과한 인접 순서이므로 바꾸지 말 것)
export const METRIC_KEYS = ['code', 'pr', 'review', 'consistency', 'issue']

export const METRIC_LABELS = {
  code: { label: '코드', hint: '제외 파일을 뺀 변경 줄 (커밋당 최대 500줄)' },
  pr: { label: 'PR', hint: '병합된 PR 수' },
  review: { label: '리뷰', hint: '남의 PR 리뷰 + 코드 코멘트 × 0.5' },
  consistency: { label: '꾸준함', hint: '커밋이 있는 주의 수' },
  issue: { label: '이슈', hint: '연 이슈 + 닫은 이슈' },
}

export const metricColor = (key, scheme) => SERIES[scheme][METRIC_KEYS.indexOf(key)]

/**
 * 점수를 지표별 몫으로 나눈다. 백엔드 scoring.compute와 같은 식이라 조각을 모두 더하면 총점이 된다.
 *   지표 점수 = 팀원 수 × 100 × 가중치 × 내 몫 / 사용한 가중치 합
 */
export function scoreParts(member, score) {
  const used = score.weights_used
  const usedSum = Object.values(used).reduce((a, b) => a + b, 0)
  const n = score.members.length
  const parts = {}
  for (const k of METRIC_KEYS) {
    parts[k] = usedSum && used[k] ? (n * 100 * used[k] * member.shares[k]) / usedSum : 0
  }
  return parts
}
