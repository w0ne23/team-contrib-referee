// 색각 이상 검증을 통과한 8색 범주 팔레트 (순서가 곧 안전장치이므로 바꾸지 말 것)
// 색은 팀원 순서(총 커밋 순)에 고정된다. 지표·기간을 바꿔도 같은 사람은 같은 색.
export const SERIES = {
  light: ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948'],
  dark: ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#0ca30c', '#9085e9', '#e66767'],
}

export const CHROME = {
  light: { surface: '#fcfcfb', text: '#0b0b0b', muted: '#898781', grid: '#e1e0d9', axis: '#c3c2b7' },
  dark: { surface: '#1a1a19', text: '#f0efec', muted: '#898781', grid: '#2c2c2a', axis: '#383835' },
}

export const OTHER_LABEL = '기타'
export const MAX_SERIES = 8
