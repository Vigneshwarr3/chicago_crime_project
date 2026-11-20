import type { TooltipContentProps } from 'recharts'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { ArrestByCrimeType } from '../api'
import { formatCompactCount, formatCount } from '../format'

const AXIS_TICK = { fill: 'var(--text-muted)', fontSize: 12 }

const SERIES = [
  { key: 'arrests', label: 'Arrest made', color: 'var(--green)' },
  { key: 'no_arrests', label: 'No arrest', color: 'var(--red)' },
] as const

function ChartTooltip({ active, payload, label }: TooltipContentProps) {
  if (!active || !payload?.length) return null
  const valueOf = (key: string) => Number(payload.find((e) => e.dataKey === key)?.value ?? 0)
  const arrests = valueOf('arrests')
  const total = arrests + valueOf('no_arrests')

  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-date">{String(label)}</div>
      {SERIES.map((s) => (
        <div key={s.key} className="chart-tooltip-row">
          <span className="line-key" style={{ background: s.color }} />
          <strong>{formatCount(valueOf(s.key))}</strong>
          <span>{s.label}</span>
        </div>
      ))}
      <div className="chart-tooltip-row">
        <span className="line-key" />
        <strong>{total ? `${((arrests / total) * 100).toFixed(1)}%` : '—'}</strong>
        <span>arrest rate</span>
      </div>
    </div>
  )
}

// Stacked bars: arrests vs. non-arrests per crime type, largest types first.
// Counts are the bar heights (not rates) so volume differences stay visible —
// the per-type rate is in the tooltip and the KPI callouts above.
export function ArrestByCrimeTypeChart({ rows }: { rows: ArrestByCrimeType[] }) {
  return (
    <>
      <div className="chart-legend">
        {SERIES.map((s) => (
          <span key={s.key} className="legend-item">
            <span className="line-key" style={{ background: s.color }} />
            {s.label}
          </span>
        ))}
      </div>

      <ResponsiveContainer width="100%" height={380}>
        <BarChart data={rows} margin={{ top: 8, right: 16, bottom: 72, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis
            dataKey="crime_type"
            tick={AXIS_TICK}
            tickLine={false}
            axisLine={{ stroke: 'var(--axis)' }}
            interval={0}
            angle={-45}
            textAnchor="end"
            height={72}
          />
          <YAxis
            tickFormatter={formatCompactCount}
            tick={AXIS_TICK}
            tickLine={false}
            axisLine={false}
            width={52}
          />
          <Tooltip content={ChartTooltip} cursor={{ fill: 'rgba(255,255,255,0.04)' }} />
          <Bar dataKey="arrests" stackId="a" fill="var(--green)" isAnimationActive={false} />
          <Bar dataKey="no_arrests" stackId="a" fill="var(--red)" isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>

      <details className="table-view">
        <summary>Show as table</summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Crime type</th>
                <th className="num">Arrests</th>
                <th className="num">No arrest</th>
                <th className="num">Arrest rate</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const total = row.arrests + row.no_arrests
                return (
                  <tr key={row.crime_type}>
                    <td>{row.crime_type}</td>
                    <td className="num">{formatCount(row.arrests)}</td>
                    <td className="num">{formatCount(row.no_arrests)}</td>
                    <td className="num">
                      {total ? `${((row.arrests / total) * 100).toFixed(1)}%` : '—'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </details>
    </>
  )
}
