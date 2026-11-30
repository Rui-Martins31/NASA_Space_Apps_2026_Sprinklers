import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Latin subset only: covers English and Portuguese, and skips the Cyrillic,
// Greek and Vietnamese font files the app never shows.
import '@fontsource/space-grotesk/latin-500.css'
import '@fontsource/space-grotesk/latin-600.css'
import '@fontsource/ibm-plex-sans/latin-400.css'
import '@fontsource/ibm-plex-sans/latin-500.css'
import '@fontsource/ibm-plex-sans/latin-600.css'
import '@fontsource/ibm-plex-mono/latin-400.css'
import '@fontsource/ibm-plex-mono/latin-500.css'
import './index.css'
import App from './App.tsx'
import { LITE } from './lib/perf'

document.documentElement.classList.toggle('lite', LITE)

// Trackpad pinch over a panel zooms the whole page (the browser's own zoom),
// which breaks the layout until a reload. Block it outside the map; pinching
// over the map still zooms the map, because MapLibre handles that itself.
window.addEventListener(
  'wheel',
  (e) => {
    if (e.ctrlKey && !(e.target as Element | null)?.closest?.('.maplibregl-canvas-container')) e.preventDefault()
  },
  { passive: false },
)
// Safari uses its own gesture events for pinch zoom
for (const type of ['gesturestart', 'gesturechange', 'gestureend']) {
  document.addEventListener(type, (e) => e.preventDefault())
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
