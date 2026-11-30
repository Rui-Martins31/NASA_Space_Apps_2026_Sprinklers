// Phone layout switch. Matches Tailwind's `sm` breakpoint (640px): below it the
// app uses the phone layout (`max-sm:` classes in CSS, `useIsPhone()` in code).
import { useSyncExternalStore } from 'react'

const PHONE_QUERY = '(max-width: 639.98px)'
const media = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(PHONE_QUERY) : null

/** Phone layout right now (for code outside React, such as the map). */
export function isPhone() {
  return media?.matches ?? false
}

/** Phone layout, re-rendering when the screen crosses the breakpoint (e.g. rotation). */
export function useIsPhone() {
  return useSyncExternalStore(
    (onChange) => {
      media?.addEventListener('change', onChange)
      return () => media?.removeEventListener('change', onChange)
    },
    isPhone,
    () => false,
  )
}

/** Height of the top bar on phones (16px margin + 48px bar); panels start below it. */
export const PHONE_TOP_BAR_PX = 64
