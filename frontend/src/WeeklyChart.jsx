import { useEffect, useState } from 'react'
import { Bar } from 'react-chartjs-2'
import {
  Chart as ChartJS, BarElement, CategoryScale, LinearScale, Tooltip, Legend,
} from 'chart.js'
import { CHROME } from './palette.js'

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip, Legend)

function useScheme() {
  const q = window.matchMedia('(prefers-color-scheme: dark)')
  const [dark, setDark] = useState(q.matches)
  useEffect(() => {
    const on = (e) => setDark(e.matches)
    q.addEventListener('change', on)
    return () => q.removeEventListener('change', on)
  }, [q])
  return dark ? 'dark' : 'light'
}

// 1년 안쪽이면 "3/10", 1년을 넘으면 연도가 필요하므로 "'24.3"
const fmtWeek = (iso, long) => {
  const [y, m, d] = iso.split('-')
  return long ? `'${y.slice(2)}.${Number(m)}` : `${Number(m)}/${Number(d)}`
}

// 누적 막대에서 그 주의 "맨 위" 조각에만 둥근 모서리를 준다
function topRadius(ctx) {
  const { datasets } = ctx.chart.data
  let top = -1
  datasets.forEach((ds, i) => {
    if (ctx.chart.isDatasetVisible(i) && ds.data[ctx.dataIndex] > 0) top = i
  })
  return ctx.datasetIndex === top ? { topLeft: 4, topRight: 4 } : 0
}

/**
 * series: [{ label, color: {light, dark}, values: number[] }]
 */
export default function WeeklyChart({ weeks, series, unit }) {
  const scheme = useScheme()
  const c = CHROME[scheme]

  const data = {
    labels: weeks.map((w) => fmtWeek(w, weeks.length > 53)),
    datasets: series.map((s) => ({
      label: s.label,
      data: s.values,
      backgroundColor: s.color[scheme],
      borderColor: c.surface,           // 조각 사이 2px 간격
      borderWidth: { top: 2 },
      borderSkipped: 'bottom',
      borderRadius: topRadius,
      stack: 'members',
      maxBarThickness: 28,
    })),
  }

  const options = {
    responsive: true,
    maintainAspectRatio: false,
    animation: { duration: 250 },
    interaction: { mode: 'index', intersect: false },   // 주 단위로 모든 팀원 값을 한 번에
    plugins: {
      legend: {
        position: 'top',
        align: 'start',
        labels: { color: c.text, boxWidth: 12, boxHeight: 12, useBorderRadius: true, borderRadius: 2, font: { size: 13 } },
      },
      tooltip: {
        filter: (item) => item.raw > 0,
        itemSort: (a, b) => b.raw - a.raw,
        callbacks: {
          title: (items) => `${weeks[items[0].dataIndex]} 주`,
          label: (item) => ` ${item.dataset.label}: ${item.raw.toLocaleString()}${unit}`,
          footer: (items) => `합계 ${items.reduce((s, i) => s + i.raw, 0).toLocaleString()}${unit}`,
        },
      },
    },
    scales: {
      x: {
        stacked: true,
        grid: { display: false },
        border: { color: c.axis },
        ticks: { color: c.muted, maxRotation: 0, autoSkipPadding: 12 },
      },
      y: {
        stacked: true,
        beginAtZero: true,
        grid: { color: c.grid },
        border: { display: false },
        ticks: { color: c.muted, precision: 0 },
      },
    },
  }

  return (
    <div className="chart-box">
      <Bar data={data} options={options} aria-label="팀원별 주간 활동 누적 막대 차트" role="img" />
    </div>
  )
}
