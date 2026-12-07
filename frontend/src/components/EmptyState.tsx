import { FireSimple } from '@phosphor-icons/react'
import { CONTINUOUS_START, DATA_END, useApp } from '../store'
import { useT } from '../i18n'

const RADIUS_STEPS = [25, 50, 100, 300, 500]

/** Total hotspots in the calendar (0 means nothing was detected). */
export function totalHotspots(calendar: { count: number }[] | null) {
  return calendar ? calendar.reduce((sum, c) => sum + c.count, 0) : 0
}

// Shown instead of numbers and charts when the area has no hotspots at all,
// so nothing on screen looks like real data when there is none.
export default function EmptyState({ compact = false }: { compact?: boolean }) {
  const t = useT()
  const radiusKm = useApp((s) => s.radiusKm)
  const dateFrom = useApp((s) => s.dateFrom)
  const dateTo = useApp((s) => s.dateTo)

  const nextRadius = RADIUS_STEPS.find((r) => r > radiusKm)
  const fullRecord = dateFrom === CONTINUOUS_START && dateTo === DATA_END

  const retry = (change: () => void) => {
    change()
    useApp.getState().analyze()
  }

  return (
    <div className={compact ? 'px-5 py-5' : 'flex flex-col items-center px-6 py-16 text-center'}>
      <div className={compact ? 'flex gap-3' : 'flex flex-col items-center gap-3'}>
        <span className="grid size-9 shrink-0 place-items-center rounded-full bg-ink-800 text-fg-muted ring-1 ring-line">
          <FireSimple size={18} />
        </span>
        <div>
          <p className="text-sm font-medium text-fg">{t('empty.title')}</p>
          <p className="mt-1 text-[13px] leading-relaxed text-fg-muted">
            {t('empty.body', { radius: radiusKm, from: dateFrom.slice(0, 4), to: dateTo.slice(0, 4) })}
            {(nextRadius || !fullRecord) && ` ${t('empty.try')}`}
          </p>
        </div>
      </div>
      {(nextRadius || !fullRecord) && (
        <div className={compact ? 'mt-3 flex flex-wrap gap-1.5 pl-12' : 'mt-4 flex flex-wrap justify-center gap-1.5'}>
          {nextRadius && (
            <button
              onClick={() => retry(() => useApp.getState().setRadius(nextRadius))}
              className="h-7 rounded-[6px] px-2.5 text-xs text-ember-300 ring-1 ring-ember-500/40 transition-colors duration-150 hover:bg-ember-500/15"
            >
              {t('empty.tryRadius', { radius: nextRadius })}
            </button>
          )}
          {!fullRecord && (
            <button
              onClick={() => retry(() => useApp.getState().setDates(CONTINUOUS_START, DATA_END))}
              className="h-7 rounded-[6px] px-2.5 text-xs text-ember-300 ring-1 ring-ember-500/40 transition-colors duration-150 hover:bg-ember-500/15"
            >
              {t('empty.fullRecord')}
            </button>
          )}
        </div>
      )}
    </div>
  )
}
