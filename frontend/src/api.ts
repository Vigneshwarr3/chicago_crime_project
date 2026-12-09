import type { FeatureCollection, Geometry } from 'geojson'

// "district" means community areas here — the backend's naming, kept so the
// value can be passed straight into /api/map and /api/trend URLs.
export type Granularity = 'district' | 'ward' | 'police_district'

export const GRANULARITIES: Record<
  Granularity,
  { label: string; singular: string; studioAreaType: string }
> = {
  district: {
    label: 'Community areas',
    singular: 'Community area',
    studioAreaType: 'community_area',
  },
  ward: { label: 'Wards', singular: 'Ward', studioAreaType: 'ward' },
  police_district: {
    label: 'Police districts',
    singular: 'Police district',
    studioAreaType: 'police_district',
  },
}

export interface AreaProperties {
  geography_id: string
  geography_type: Granularity
  name: string | null
  crime_count: number
  source: 'historical' | 'prediction'
}

export type AreaCollection = FeatureCollection<Geometry, AreaProperties>

export interface TrendPoint {
  date: string
  count: number
}

export interface Trend {
  granularity: Granularity
  geography_id: number | null
  last_actual_date: string | null
  actual: TrendPoint[]
  predicted: TrendPoint[]
}

export interface StudioItem {
  area_id: number | null
  area_name: string | null
  crime_type: string | null
  crime_type_kind: 'specific' | 'broad_rollup' | 'total' | null
  predicted_count: number | null
  predicted_count_low: number | null
  predicted_count_high: number | null
  safety_score: number | null
  // Broad categories ("property_count", "violent_count", ...).
  top_crime_1: string | null
  top_crime_2: string | null
  top_crime_3: string | null
  // Specific types ("THEFT", "BATTERY", ...).
  top_specific_crime_1: string | null
  top_specific_crime_2: string | null
  top_specific_crime_3: string | null
  target_date: string | null
}

export interface StudioSnapshot {
  area_type: string
  target_date: string | null
  count: number
  items: StudioItem[]
}

// --- Analytics page -------------------------------------------------------

export interface HeatmapCell {
  day_of_week: number // 0=Sunday .. 6=Saturday (see DAY_LABELS in format.ts)
  hour: number // 0-23
  count: number
}

export interface PatternInsights {
  total_incidents: number
  peak_hour: number
  peak_hour_count: number
  peak_day: number
  peak_day_count: number
  peak_slot_day: number
  peak_slot_hour: number
  peak_slot_count: number
}

export interface CrimeTypeArrestRate {
  crime_type: string
  arrest_rate: number // percent, 0-100
  arrests: number
  total: number
}

export interface KpiSummary {
  overall_arrest_rate: number
  total_arrests: number
  no_arrest_count: number
  highest_arrest_type: CrimeTypeArrestRate | null
  lowest_arrest_type: CrimeTypeArrestRate | null
}

export interface ArrestByCrimeType {
  crime_type: string
  arrests: number
  no_arrests: number
}

export interface AnalyticsResponse {
  start_year: number
  end_year: number
  // Scopes heatmap/pattern_insights only — the KPI and arrest-by-type figures
  // are cross-type comparisons and always span every type in the year range.
  crime_type: string | null
  crime_types: string[]
  heatmap: HeatmapCell[]
  pattern_insights: PatternInsights
  kpis: KpiSummary
  arrest_by_crime_type: ArrestByCrimeType[]
}

// --- Architecture page ----------------------------------------------------

export interface StatsSummary {
  total_crimes: number
  top_offense_types: { offense_type: string; count: number }[]
  date_range_start: string | null
  date_range_end: string | null
}

export interface AssistantHealth {
  status: 'ok' | 'degraded' | 'down'
  checks: Record<string, boolean>
}

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

function buildUrl(path: string, params: Record<string, string | number | null | undefined> = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined) query.set(key, String(value))
  }
  const qs = query.toString()
  return `${BASE_URL}${path}${qs ? `?${qs}` : ''}`
}

export const endpoints = {
  map: (granularity: Granularity, date: string | null) =>
    buildUrl(`/api/map/${granularity}`, { date }),
  trend: (granularity: Granularity, days: number, geographyId: string | null) =>
    buildUrl(`/api/trend/${granularity}`, { days, geography_id: geographyId }),
  studio: (
    areaType: string,
    params: { area_id?: string; crime_type_kind?: string; date?: string | null },
  ) => buildUrl(`/api/studio/${areaType}`, params),
  analytics: (params: { start_year: number; end_year: number; crime_type?: string | null }) =>
    buildUrl('/api/analytics', params),
  summary: () => buildUrl('/api/stats/summary'),
  // Served by the chat service, not the data API (same origin, see frontend/nginx.conf).
  assistantHealth: () => '/rag-api/health',
}
