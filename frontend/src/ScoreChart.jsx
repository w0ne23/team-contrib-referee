import { Bar } from 'react-chartjs-2'
import { BarElement, CategoryScale, Chart as ChartJS, LinearScale, Tooltip } from 'chart.js'
import { CHROME, SERIES } from './palette.js'
import { useScheme } from './useScheme.js'

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip)

// 팀 평균(100) 기준선과 막대 끝 점수 라벨을 그리는 작은 플러그인
const overlay = {
  id: 'scoreOverlay',
  afterDatasetsDraw(chart, _args, opts) {
    const { ctx, chartArea, scales } = chart
    const x = scales.x.getPixelForValue(100)
    ctx.save()
    ctx.strokeStyle = opts.lineColor
    ctx.lineWidth = 1.5
    ctx.setLineDash([4, 4])
    ctx.beginPath()
    ctx.moveTo(x, chartArea.top - 6)
    ctx.lineTo(x, chartArea.bottom)
    ctx.stroke()
    ctx.setLineDash([])
    ctx.fillStyle = opts.mutedColor
    ctx.font = '12px system-ui, sans-serif'
    ctx.textAlign = 'center'
    ctx.fillText('팀 평균 100', x, chartArea.top - 10)

    ctx.fillStyle = opts.textColor
    ctx.font = '600 13px system-ui, sans-serif'
    ctx.textAlign = 'left'
    ctx.textBaseline = 'middle'
    chart.getDatasetMeta(0).data.forEach((bar, i) => {
      const v = chart.data.datasets[0].data[i]
      if (v != null) ctx.fillText(v.toFixed(1), bar.x + 6, bar.y)
    })
    ctx.restore()
  },
}

export default function ScoreChart({ members }) {
  const scheme = useScheme()
  const c = CHROME[scheme]
  const max = Math.max(150, ...members.map((m) => m.score ?? 0))

  const data = {
    labels: members.map((m) => m.display_name),
    datasets: [{
      label: '기여도 점수',
      data: members.map((m) => m.score),
      backgroundColor: SERIES[scheme][0],
      borderRadius: { topRight: 4, bottomRight: 4 },
      borderSkipped: 'start',
      barThickness: 22,
    }],
  }

  const options = {
    indexAxis: 'y',
    responsive: true,
    maintainAspectRatio: false,
    animation: { duration: 300 },
    layout: { padding: { top: 20, right: 48 } },
    plugins: {
      legend: { display: false },
      tooltip: { callbacks: { label: (item) => ` ${item.raw?.toFixed(1)}점 (팀 평균 100)` } },
      scoreOverlay: { lineColor: c.axis, mutedColor: c.muted, textColor: c.text },
    },
    scales: {
      x: {
        min: 0,
        suggestedMax: Math.ceil(max / 50) * 50,
        grid: { color: c.grid },
        border: { display: false },
        ticks: { color: c.muted, stepSize: 50 },
      },
      y: {
        grid: { display: false },
        border: { color: c.axis },
        ticks: { color: c.text, font: { size: 13 } },
      },
    },
  }

  return (
    <div className="chart-box" style={{ height: 64 + members.length * 44 }}>
      <Bar data={data} options={options} plugins={[overlay]} role="img"
        aria-label={`팀원별 기여도 점수: ${members.map((m) => `${m.display_name} ${m.score ?? '없음'}점`).join(', ')}`} />
    </div>
  )
}
