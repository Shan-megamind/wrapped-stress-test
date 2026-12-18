import { monthShort, type MonthRow } from './data'

const W = 420
const H = 190
const PAD = { l: 34, r: 14, t: 18, b: 26 }

/** Compact Jan–Dec accuracy curve for the full cohort, with March marked. */
export function Curve({ monthly }: { monthly: MonthRow[] }) {
  const x = (i: number) => PAD.l + (i * (W - PAD.l - PAD.r)) / (monthly.length - 1)
  const y = (v: number) => PAD.t + ((100 - v) * (H - PAD.t - PAD.b)) / 100
  const pts = monthly.map((m, i) => [x(i), y(m.accuracy_pct ?? 0)] as const)
  const path = pts.map(([px, py], i) => `${i ? 'L' : 'M'}${px.toFixed(1)} ${py.toFixed(1)}`).join(' ')
  const mar = monthly[2]
  const dec = monthly[11]
  const label = monthly.map((m) => `${monthShort(m.month)} ${m.accuracy_pct}%`).join(', ')

  return (
    <figure className="curve">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Share of calls that held, by month of the call: ${label}.`}>
        {[0, 50, 100].map((v) => (
          <g key={v}>
            <line className="curve-grid" x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} />
            <text className="curve-axis" x={PAD.l - 6} y={y(v) + 4} textAnchor="end">
              {v}%
            </text>
          </g>
        ))}
        <path className="curve-line" d={path} />
        {pts.map(([px, py], i) => (
          <circle key={i} className={i === 2 ? 'curve-pt is-march' : 'curve-pt'} cx={px} cy={py} r={i === 2 ? 5.5 : 2.6} />
        ))}
        <line className="curve-march-rule" x1={pts[2][0]} x2={pts[2][0]} y1={pts[2][1] + 8} y2={H - PAD.b} />
        <text className="curve-note is-march" x={pts[2][0] + 9} y={pts[2][1] + 20}>
          March {mar.accuracy_pct}%
        </text>
        <text className="curve-note" x={pts[11][0]} y={pts[11][1] - 10} textAnchor="end">
          Dec {dec.accuracy_pct}%
        </text>
        {monthly.map((m, i) => (
          <text key={m.month} className={i === 2 ? 'curve-month is-march' : 'curve-month'} x={x(i)} y={H - 8} textAnchor="middle">
            {monthShort(m.month).slice(0, 1)}
          </text>
        ))}
      </svg>
      <figcaption>
        Share of calls that held, by the month the call was made. December is 100% because by then the call uses the
        whole year.
      </figcaption>
    </figure>
  )
}
