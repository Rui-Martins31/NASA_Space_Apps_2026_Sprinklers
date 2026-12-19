// App-wide state in one place (zustand). Components read what they need
// with useApp((s) => s.something) and call actions like useApp.getState().analyze().
import { create } from 'zustand'
import { toast } from 'sonner'
import { countHotspots, fetchCapabilities, fetchFeature, usingMock, type Capabilities } from './api/client'
import { translate, type Lang } from './i18n'
import { fetchMetric, MetricMissing, type MetricResponse } from './api/metrics'
import { DEFAULT_SELECTION } from './lib/metricsCatalog'
import { LITE } from './lib/perf'
import type { AnomalyEntry, AreaQuery, CalendarEntry, Hotspot, ModisCell, Place, View } from './types'

/** First day of the archive; early months can be selected in shorter periods. */
export const DATA_START = '2000-11-01'
/** First month of the longest uninterrupted, fully observed period. */
export const CONTINUOUS_START = '2002-05-01'
/** Last complete day in the published MODIS lote 1 archive. */
export const DATA_END = '2025-12-31'
/** First day of the last twelve complete months in the published archive. */
export const RECENT_START = (() => {
  const date = new Date(`${DATA_END}T00:00:00Z`)
  date.setUTCMonth(date.getUTCMonth() - 11, 1)
  return date.toISOString().slice(0, 10)
})()
export const MAX_MAP_POINTS = 5000

export type CalendarScale = 'absolute' | 'relative' | 'anomaly'

/** A sub-period whose hotspots are on the map (e.g. one month clicked in the calendar). */
export interface HotspotWindow {
  from: string
  to: string
  year: number
  month: number
}

export type MetricResult =
  | { status: 'loading' }
  | { status: 'ok'; data: MetricResponse }
  | { status: 'missing' } // backend does not offer this metric yet
  | { status: 'error'; message: string }

function initialMetrics(): string[] {
  try {
    const saved = JSON.parse(localStorage.getItem('firecal-metrics') ?? 'null')
    // older versions saved codes with a hyphen (cal-05); the backend uses cal_05
    if (Array.isArray(saved)) return saved.map((c) => String(c).replace(/-/g, '_'))
  } catch {
    /* storage not available */
  }
  return DEFAULT_SELECTION
}

function initialLang(): Lang {
  try {
    const saved = localStorage.getItem('firecal-lang')
    if (saved === 'en' || saved === 'pt') return saved
  } catch {
    /* storage not available */
  }
  return navigator.language?.startsWith('pt') ? 'pt' : 'en'
}

interface AppState {
  capabilities: Capabilities | null
  loadCapabilities: () => Promise<void>
  lang: Lang
  place: Place | null
  radiusKm: number
  dateFrom: string
  dateTo: string

  status: 'idle' | 'loading' | 'ready'
  hotspotTotal: number | null // number of hotspots in the area and period (from the hotspots endpoint)
  hotspotTotalStatus: 'idle' | 'loading' | 'ready' | 'error'
  calendar: CalendarEntry[] | null
  anomalies: AnomalyEntry[] | null
  hotspots: Hotspot[] | null
  hotspotsLoading: boolean
  hotspotWindow: HotspotWindow | null
  modisCells: ModisCell[] | null
  modisCellsLoading: boolean
  modisCellsWindow: HotspotWindow | null
  modisCellsTruncated: boolean

  view: View | null // which result panel is open
  panelCollapsed: boolean // phone layout: area panel folded down to its header
  calendarScale: CalendarScale

  metricSelection: string[] // metric codes the user wants to see
  metricResults: Record<string, MetricResult>
  metricsFor: string // which area/period the results belong to

  basemap: 'dark' | 'satellite'
  terrain3d: boolean
  replayTime: number | null // ms timestamp shown by the replay, null = show everything
  replayPlaying: boolean

  setLang: (l: Lang) => void
  setPlace: (p: Place | null) => void
  setRadius: (km: number) => void
  setDates: (from: string, to: string) => void
  openView: (v: View | null) => void
  setPanelCollapsed: (collapsed: boolean) => void
  setCalendarScale: (s: CalendarScale) => void
  analyze: () => Promise<void>
  loadHotspots: (window?: HotspotWindow) => Promise<void>
  clearHotspots: () => void
  loadModisCells: (window: HotspotWindow) => Promise<void>
  setBasemap: (b: 'dark' | 'satellite') => void
  setTerrain3d: (on: boolean) => void
  setReplay: (time: number | null, playing?: boolean) => void
  setMetricSelection: (codes: string[]) => void
  loadMetrics: () => Promise<void>
}

function request(s: AppState, extra: Partial<AreaQuery> = {}): AreaQuery {
  return {
    lat: s.place!.lat,
    lon: s.place!.lon,
    radiusKm: s.radiusKm,
    dateFrom: s.dateFrom,
    dateTo: s.dateTo,
    ...extra,
  }
}

const noHotspots = { hotspots: null, hotspotWindow: null, replayTime: null, replayPlaying: false }
const noModisCells = { modisCells: null, modisCellsWindow: null, modisCellsLoading: false, modisCellsTruncated: false }
const noTotal = { hotspotTotal: null, hotspotTotalStatus: 'idle' as const }

export const useApp = create<AppState>((set, get) => ({
  capabilities: usingMock ? {
    series: 'demo', unit: 'demo_hotspots', coverage: { from: DATA_START, to: DATA_END },
    features: [], individual_hotspots: true,
  } : {
    series: 'modis', unit: 'cell_days', coverage: { from: DATA_START, to: DATA_END },
    features: ['calendar', 'cal_01', 'cal_03', 'cal_04', 'cal_05',
      'cal_06', 'cal_07', 'cal_08', 'esp_01', 'esp_02', 'esp_03', 'esp_06'],
    individual_hotspots: false,
    monthly_cells: true,
  },
  loadCapabilities: async () => {
    if (usingMock) return
    try { set({ capabilities: await fetchCapabilities() }) }
    catch { /* Requests retain server errors; never claim hotspot support without metadata. */ }
  },
  lang: initialLang(),
  place: null,
  radiusKm: 50,
  dateFrom: RECENT_START,
  dateTo: DATA_END,

  status: 'idle',
  hotspotTotal: null,
  hotspotTotalStatus: 'idle',
  calendar: null,
  anomalies: null,
  hotspots: null,
  hotspotsLoading: false,
  hotspotWindow: null,
  modisCells: null,
  modisCellsLoading: false,
  modisCellsWindow: null,
  modisCellsTruncated: false,
  view: null,
  panelCollapsed: false,
  calendarScale: 'absolute',
  metricSelection: initialMetrics(),
  metricResults: {},
  metricsFor: '',

  basemap: 'dark',
  terrain3d: !LITE, // 3D terrain is the heaviest map feature: off by default on weak hardware
  replayTime: null,
  replayPlaying: false,

  setLang: (lang) => {
    try {
      localStorage.setItem('firecal-lang', lang)
    } catch {
      /* storage not available */
    }
    document.documentElement.lang = lang
    set({ lang })
  },
  // A new place or new parameters make old results stale.
  setPlace: (place) =>
    set({ place, status: 'idle', calendar: null, anomalies: null, view: null, panelCollapsed: false, ...noHotspots, ...noModisCells, ...noTotal }),
  setRadius: (radiusKm) => set({ radiusKm, status: 'idle', calendar: null, anomalies: null, view: null, ...noHotspots, ...noModisCells, ...noTotal }),
  setDates: (dateFrom, dateTo) => set({ dateFrom, dateTo, status: 'idle', calendar: null, anomalies: null, view: null, ...noHotspots, ...noModisCells, ...noTotal }),
  setBasemap: (basemap) => set({ basemap }),
  setTerrain3d: (terrain3d) => set({ terrain3d }),
  setReplay: (replayTime, playing) => set({ replayTime, replayPlaying: playing ?? (replayTime !== null && get().replayPlaying) }),
  openView: (view) => set({ view }),
  setPanelCollapsed: (panelCollapsed) => set({ panelCollapsed }),
  setCalendarScale: (calendarScale) => set({ calendarScale }),
  clearHotspots: () => set(noHotspots),
  loadModisCells: async (window) => {
    const s = get()
    if (!s.place || !s.capabilities?.monthly_cells) return
    const key = `${s.place.lat},${s.place.lon},${s.radiusKm},${window.from},${window.to}`
    set({ modisCells: null, modisCellsWindow: window, modisCellsLoading: true, modisCellsTruncated: false })
    try {
      const res = await fetchFeature('monthly-cells', request(s, { dateFrom: window.from, dateTo: window.to }))
      const current = get()
      const currentWindow = current.modisCellsWindow
      if (!current.place || !currentWindow ||
          `${current.place.lat},${current.place.lon},${current.radiusKm},${currentWindow.from},${currentWindow.to}` !== key) return
      set({ modisCells: res.cells ?? [], modisCellsLoading: false, modisCellsTruncated: res.truncated ?? false })
    } catch (e) {
      if (get().modisCellsWindow !== window) return
      set(noModisCells)
      toast.error(translate(get().lang, 'toast.monthlyCellsFailed'), { description: (e as Error).message })
    }
  },
  setMetricSelection: (metricSelection) => {
    try {
      localStorage.setItem('firecal-metrics', JSON.stringify(metricSelection))
    } catch {
      /* storage not available */
    }
    set({ metricSelection })
    get().loadMetrics()
  },

  // Fetches the selected metrics that are not loaded yet for the current area and period.
  loadMetrics: async () => {
    const s = get()
    if (!s.place) return
    const key = `${s.place.lat},${s.place.lon},${s.radiusKm},${s.dateFrom},${s.dateTo}`
    const results = s.metricsFor === key ? { ...s.metricResults } : {}
    const todo = s.metricSelection.filter((c) =>
      (usingMock || s.capabilities?.features.includes(c)) && (!results[c] || results[c].status === 'error'))
    if (!todo.length && s.metricsFor === key) return
    for (const c of todo) results[c] = { status: 'loading' }
    set({ metricResults: results, metricsFor: key })
    const q = request(s)
    await Promise.all(
      todo.map(async (code) => {
        let r: MetricResult
        try {
          r = { status: 'ok', data: await fetchMetric(code, q) }
        } catch (e) {
          r = e instanceof MetricMissing ? { status: 'missing' } : { status: 'error', message: (e as Error).message }
        }
        if (get().metricsFor === key) set({ metricResults: { ...get().metricResults, [code]: r } })
      }),
    )
  },

  analyze: async () => {
    const s = get()
    if (!s.place) return
    set({ status: 'loading' })
    // Total hotspots, in parallel with the calendar (it can take longer for big areas)
    const q = request(s)
    const key = JSON.stringify(q)
    if (s.capabilities?.individual_hotspots) {
      set({ hotspotTotal: null, hotspotTotalStatus: 'loading' })
      countHotspots(q)
        .then((n) => JSON.stringify(request(get())) === key && set({ hotspotTotal: n, hotspotTotalStatus: 'ready' }))
        .catch(() => JSON.stringify(request(get())) === key && set({ hotspotTotal: null, hotspotTotalStatus: 'error' }))
    }
    try {
      let res
      if (!usingMock && !s.capabilities?.features.includes('all')) {
        // The monthly MODIS release publishes its calendar, not /api/all.
        res = await fetchFeature('calendar', q)
      } else {
        try {
          res = await fetchFeature('all', q)
        } catch {
          // A real-data backend may have a calendar but no historical reference yet.
          res = await fetchFeature('calendar', q)
        }
      }
      if (!get().place || JSON.stringify(request(get())) !== key) return
      const calendar = res.calendar ?? []
      set({ status: 'ready', calendar, anomalies: res.anomalies ?? null, view: get().view ?? 'calendar' })
      if (get().capabilities?.monthly_cells && !get().modisCellsWindow) {
        const peak = calendar.reduce<CalendarEntry | null>((best, row) => !best || row.count > best.count ? row : best, null)
        if (peak && peak.count > 0) {
          const month = String(peak.month).padStart(2, '0')
          const from = `${peak.year}-${month}-01`
          const to = `${peak.year}-${month}-${String(new Date(peak.year, peak.month, 0).getDate()).padStart(2, '0')}`
          void get().loadModisCells({ from: from < q.dateFrom ? q.dateFrom : from, to: to > q.dateTo ? q.dateTo : to, year: peak.year, month: peak.month })
        }
      }
    } catch (e) {
      if (!get().place || JSON.stringify(request(get())) !== key) return
      set({ status: 'idle' })
      toast.error(translate(get().lang, 'toast.analyzeFailed'), { description: (e as Error).message })
    }
  },

  loadHotspots: async (window) => {
    const s = get()
    if (!s.place || !s.capabilities?.individual_hotspots) return
    const lang = s.lang
    set({ hotspotsLoading: true, replayTime: null, replayPlaying: false })
    try {
      const range = window ? { dateFrom: window.from, dateTo: window.to } : {}
      const res = await fetchFeature('hotspots', request(s, { maxPoints: MAX_MAP_POINTS, ...range }))
      const hotspots = res.hotspots ?? []
      if (!hotspots.length) {
        set({ hotspotsLoading: false, ...noHotspots })
        toast(translate(lang, 'empty.toastTitle'), { description: translate(lang, 'empty.toastBody') })
        return
      }
      set({ hotspots, hotspotWindow: window ?? null, hotspotsLoading: false })
      toast.success(translate(lang, 'toast.hotspotsShown', { count: hotspots.length.toLocaleString('en') }), {
        description:
          hotspots.length >= MAX_MAP_POINTS ? translate(lang, 'toast.hotspotsSample', { max: MAX_MAP_POINTS.toLocaleString('en') }) : undefined,
      })
    } catch (e) {
      set({ hotspotsLoading: false })
      toast.error(translate(lang, 'toast.hotspotsFailed'), { description: (e as Error).message })
    }
  },
}))
