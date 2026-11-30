import { Bar } from 'react-chartjs-2'
import { BarElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, Tooltip } from 'chart.js'
import { METRIC_KEYS, METRIC_LABELS, metricColor, scoreParts } from './metrics.js'
import { CHROME } from './palette.js'
import { useScheme } from './useScheme.js'

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip, Legend)

// 팀 평균(100) 기준선과 막대 끝 총점 라벨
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

    // 각 행의 마지막(보이는) 조각 끝에 총점
    ctx.fillStyle = opts.textColor
    ctx.font = '600 13px system-ui, sans-serif'
    ctx.textAlign = 'left'
    ctx.textBaseline = 'middle'
    opts.totals.forEach((total, i) => {
      if (total == null) return
      let end = scales.x.getPixelForValue(0)
      chart.data.datasets.forEach((ds, d) => {
        const bar = chart.getDatasetMeta(d).data[i]
        if (chart.isDatasetVisible(d) && ds.data[i] > 0 && bar) end = Math.max(end, bar.x)
      })
      const y = chart.getDatasetMeta(0).data[i]?.y
      if (y != null) ctx.fillText(total.toFixed(1), end + 6, y)
    })
    ctx.restore()
  },
}

// 행의 맨 오른쪽 조각만 끝을 둥글게
function endRadius(ctx) {
  const { datasets } = ctx.chart.data
  let last = -1
  datasets.forEach((ds, d) => {
    if (ctx.chart.isDatasetVisible(d) && ds.data[ctx.dataIndex] > 0) last = d
  })
  return ctx.datasetIndex === last ? { topRight: 4, bottomRight: 4 } : 0
}

export default function ScoreChart({ score }) {
  const scheme = useScheme()
  const c = CHROME[scheme]
  const members = score.members.filter((m) => m.score != null)
  const parts = members.map((m) => scoreParts(m, score))
  const used = METRIC_KEYS.filter((k) => score.weights_used[k])
  const max = Math.max(150, ...members.map((m) => m.score))

  const data = {
    labels: members.map((m) => m.display_name),
    datasets: used.map((k) => ({
      label: METRIC_LABELS[k].label,
      metric: k,
      data: parts.map((p) => +p[k].toFixed(2)),
      backgroundColor: metricColor(k, scheme),
      borderColor: c.surface,            // 조각 사이 2px 간격
      borderWidth: { right: 2 },
      borderSkipped: 'start',
      borderRadius: endRadius,
      stack: 'score',
      barThickness: 24,
    })),
  }

  const options = {
    indexAxis: 'y',
    responsive: true,
    maintainAspectRatio: false,
    animation: { duration: 300 },
    layout: { padding: { top: 20, right: 52 } },
    interaction: { mode: 'nearest', intersect: true },
    plugins: {
      legend: {
        position: 'top',
        align: 'start',
        labels: { color: c.text, boxWidth: 12, boxHeight: 12, useBorderRadius: true, borderRadius: 2, padding: 14 },
      },
      tooltip: {
        callbacks: {
          title: (items) => items[0].label,
          label: (item) => {
            const m = members[item.dataIndex]
            const k = item.dataset.metric
            return ` ${METRIC_LABELS[k].label}: ${item.raw.toFixed(1)}점 (팀 ${METRIC_LABELS[k].label}의 ${(m.shares[k] * 100).toFixed(0)}%)`
          },
          footer: (items) => `총점 ${members[items[0].dataIndex].score.toFixed(1)}점`,
        },
      },
      scoreOverlay: {
        lineColor: c.axis, mutedColor: c.muted, textColor: c.text,
        totals: members.map((m) => m.score),
      },
    },
    scales: {
      x: {
        stacked: true,
        min: 0,
        suggestedMax: Math.ceil(max / 50) * 50,
        grid: { color: c.grid },
        border: { display: false },
        ticks: { color: c.muted, stepSize: 50 },
      },
      y: {
        stacked: true,
        grid: { display: false },
        border: { color: c.axis },
        ticks: { color: c.text, font: { size: 13 } },
      },
    },
  }

  const summary = members.map((m, i) =>
    `${m.display_name} ${m.score.toFixed(1)}점(${used.map((k) => `${METRIC_LABELS[k].label} ${parts[i][k].toFixed(0)}`).join(', ')})`,
  ).join('; ')

  return (
    <div className="chart-box" style={{ height: 96 + members.length * 48 }}>
      <Bar data={data} options={options} plugins={[overlay]} role="img" aria-label={`항목별 기여도 점수 구성: ${summary}`} />
    </div>
  )
}
