import type { KpiSummary } from '../api'
import { formatCount } from '../format'

const pct = (n: number) => `${n.toFixed(1)}%`

// Arrest headline numbers. Always span every crime type in the year range —
// see ArrestAnalyticsCard for why the crime-type filter doesn't apply here.
export function KpiCard({ kpis }: { kpis: KpiSummary }) {
  return (
    <>
      <div className="stat-tiles">
        <div className="stat-tile">
          <span className="stat-tile-label">Arrest rate</span>
          <span className="stat-tile-value">{pct(kpis.overall_arrest_rate)}</span>
          <span className="stat-tile-sub">of all incidents</span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Arrests made</span>
          <span className="stat-tile-value">{formatCount(kpis.total_arrests)}</span>
          <span className="stat-tile-sub">incidents</span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">No arrest</span>
          <span className="stat-tile-value">{formatCount(kpis.no_arrest_count)}</span>
          <span className="stat-tile-sub">incidents</span>
        </div>
      </div>

      <div className="kpi-callouts">
        {kpis.highest_arrest_type && (
          <p>
            <span className="kpi-callout-label">Highest arrest rate</span>
            <strong>{kpis.highest_arrest_type.crime_type}</strong>{' '}
            {pct(kpis.highest_arrest_type.arrest_rate)} (
            {formatCount(kpis.highest_arrest_type.arrests)} of{' '}
            {formatCount(kpis.highest_arrest_type.total)})
          </p>
        )}
        {kpis.lowest_arrest_type && (
          <p>
            <span className="kpi-callout-label">Lowest arrest rate</span>
            <strong>{kpis.lowest_arrest_type.crime_type}</strong>{' '}
            {pct(kpis.lowest_arrest_type.arrest_rate)} (
            {formatCount(kpis.lowest_arrest_type.arrests)} of{' '}
            {formatCount(kpis.lowest_arrest_type.total)})
          </p>
        )}
      </div>
    </>
  )
}
