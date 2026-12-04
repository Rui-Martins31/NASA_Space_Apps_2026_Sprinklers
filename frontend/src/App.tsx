import { lazy, Suspense } from 'react'
import { useEffect } from 'react'
import { Toaster } from 'sonner'
import { X } from '@phosphor-icons/react'
import GlobeMap from './components/GlobeMap'
import SearchBar from './components/SearchBar'
import AreaPanel from './components/AreaPanel'
import AnalysesMenu from './components/AnalysesMenu'
import ReplayBar from './components/ReplayBar'
import MapModeToggle from './components/MapModeToggle'
import { usingMock } from './api/client'
import { useApp } from './store'
import { monthName, useT } from './i18n'
import LangSwitch from './components/LangSwitch'

// The results panel (charts, export, animations) is most of the JavaScript and
// is not needed until the first analysis, so it loads in its own chunk.
const loadResultsDrawer = () => import('./components/ResultsDrawer')
const ResultsDrawer = lazy(loadResultsDrawer)
// Start fetching it as soon as a place is picked, so it is ready when results open.
useApp.subscribe((s, prev) => {
  if (s.place && !prev.place) void loadResultsDrawer()
})

// Shown when the map is filtered to one month clicked in the calendar (W11 / C8)
function MonthFilterChip() {
  const t = useT()
  const win = useApp((s) => s.hotspotWindow)
  const lang = useApp((s) => s.lang)
  if (!win) return null
  return (
    <div className="glass absolute top-4 left-1/2 z-20 flex h-10 max-w-[calc(100vw-32px)] -translate-x-1/2 items-center gap-2 rounded-full pr-1.5 pl-4 text-sm whitespace-nowrap max-sm:top-[124px] animate-[panel-in_240ms_cubic-bezier(0.23,1,0.32,1)]">
      <span className="size-2 rounded-full bg-ember-500" />
      {t('filter.showing', { month: `${monthName(win.month, lang, 'long')} ${win.year}` })}
      <button
        onClick={() => useApp.getState().loadHotspots()}
        className="ml-1 flex h-7 items-center gap-1 rounded-full px-2.5 text-xs text-fg-muted ring-1 ring-line hover:bg-ink-700 hover:text-fg"
      >
        {t('filter.clear')}
      </button>
      <button
        onClick={() => useApp.getState().clearHotspots()}
        aria-label={t('close')}
        className="grid size-7 place-items-center rounded-full text-fg-muted hover:bg-ink-700 hover:text-fg"
      >
        <X size={14} />
      </button>
    </div>
  )
}

export default function App() {
  const t = useT()
  const place = useApp((s) => s.place)
  const capabilities = useApp((s) => s.capabilities)
  useEffect(() => { void useApp.getState().loadCapabilities() }, [])

  return (
    <main className="relative h-full w-full overflow-hidden bg-ink-950">
      <GlobeMap />

      {/* Left column: search + area panel. On phones the search shares the top row
          with the menu button (48px + 12px gap), and the area panel becomes a bottom sheet. */}
      <div className="pointer-events-none absolute top-4 left-4 z-30 flex w-[min(380px,calc(100vw-32px))] flex-col max-sm:w-[calc(100vw-92px)]">
        <div className="pointer-events-auto">
          <SearchBar />
        </div>
        <div className="pointer-events-auto">
          <AreaPanel />
        </div>
      </div>

      {capabilities?.individual_hotspots && <MonthFilterChip />}

      {/* Top right: brand, language, analyses menu */}
      <div className="absolute top-4 right-4 z-30 flex items-center gap-3">
        <div className="glass hidden h-12 items-center gap-2.5 rounded-[14px] px-4 lg:flex">
          <span className="size-2.5 rounded-full bg-ember-500 shadow-[0_0_12px_#ff6b1a]" />
          <span className="font-display text-[15px] font-semibold tracking-tight">FireCal</span>
          <span className="text-xs text-fg-muted">{t('brand.sub')}</span>
          {usingMock && <span className="rounded-[6px] bg-ink-700 px-1.5 py-0.5 font-mono text-[10px] text-fg-muted">{t('mock')}</span>}
        </div>
        <LangSwitch className="glass h-12 rounded-[14px] p-1.5 max-sm:hidden" />
        <AnalysesMenu />
      </div>

      {/* First-visit hint */}
      {!place && (
        <div className="pointer-events-none absolute bottom-10 left-1/2 z-10 w-[calc(100vw-32px)] max-w-xl -translate-x-1/2 text-center max-sm:bottom-[calc(24px+env(safe-area-inset-bottom))]">
          <p className="font-display text-2xl font-medium tracking-tight max-sm:text-xl">{t('hero.title')}</p>
          <p className="mt-1.5 text-sm text-fg-muted">{t('hero.sub')}</p>
        </div>
      )}

      <MapModeToggle />
      <ReplayBar />
      <Suspense fallback={null}>
        <ResultsDrawer />
      </Suspense>
      <Toaster theme="dark" position="top-center" offset={64} mobileOffset={{ top: 76, left: 16, right: 16 }} toastOptions={{ style: { fontFamily: 'IBM Plex Sans', background: '#0d1117' } }} />
    </main>
  )
}
