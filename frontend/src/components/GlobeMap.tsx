import { useEffect, useRef } from 'react'
import * as maplibregl from 'maplibre-gl'
// Vite does not copy MapLibre's web worker automatically, so we point to it explicitly.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { useApp } from '../store'
import { circlePolygon, zoomForRadius } from '../lib/geo'
import { isPhone, PHONE_TOP_BAR_PX } from '../lib/responsive'
import { addBaseLayers, addHotspotLayers, addMonthlyCellLayers, EMBER, replayFadeMs, setBasemap, setHotspotReplay, setTerrain } from '../lib/mapLayers'
import { FLAME_VARIANTS } from '../lib/flames'
import { MAP_PIXEL_RATIO, REDUCED_MOTION } from '../lib/perf'
import { monthName, translate } from '../i18n'

// Free dark basemap (CARTO Dark Matter, OpenStreetMap data, attribution shown on the map).
const STYLE_URL = 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json'

// Keep the area centered in the free space between the left panel and the results panel.
// Phones: centered in the space between the top bar and the area sheet at the bottom.
const areaOffset = (): [number, number] => {
  if (isPhone()) {
    const sheet = document.querySelector('[data-area-panel]')?.getBoundingClientRect().height ?? 0
    return [0, (PHONE_TOP_BAR_PX - sheet) / 2]
  }
  return useApp.getState().view ? [-90, 0] : [190, 0]
}
/** Phones show about half the width of a laptop screen: zoom out one level to fit the same area. */
const areaZoom = (radiusKm: number) => zoomForRadius(radiusKm) - (isPhone() ? 1 : 0)
// Tilt the camera when looking at an area, so the relief is visible.
const areaPitch = () => (useApp.getState().terrain3d ? 55 : 0)

const DAY = 86_400_000
/** Intro spin: one full turn of the globe, then the map goes idle. */
const SPIN_DEGREES = 360
const SPIN_DEG_PER_SECOND = 6
/** The spin only runs while zoomed out this far. */
const SPIN_MAX_ZOOM = 3

maplibregl.setWorkerUrl(workerUrl)

export default function GlobeMap() {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const markerRef = useRef<maplibregl.Marker | null>(null)
  const manualCamera = useRef(false)
  const pauseFlames = useRef<(() => void) | undefined>(undefined)
  const readyRef = useRef(false)

  const place = useApp((s) => s.place)
  const radiusKm = useApp((s) => s.radiusKm)
  const hotspots = useApp((s) => s.hotspots)
  const modisCells = useApp((s) => s.modisCells)
  const modisCellsWindow = useApp((s) => s.modisCellsWindow)
  const modisCellsLoading = useApp((s) => s.modisCellsLoading)
  const modisCellsTruncated = useApp((s) => s.modisCellsTruncated)
  const lang = useApp((s) => s.lang)
  const drawerOpen = useApp((s) => s.view !== null)
  const basemap = useApp((s) => s.basemap)
  const terrain3d = useApp((s) => s.terrain3d)
  const panelCollapsed = useApp((s) => s.panelCollapsed)
  const replaying = useApp((s) => s.replayTime !== null)

  // 1. Create the map once
  useEffect(() => {
    if (!container.current) return
    const map = new maplibregl.Map({
      container: container.current,
      style: STYLE_URL,
      center: [-12, 28],
      zoom: 1.7,
      maxPitch: 75,
      pixelRatio: MAP_PIXEL_RATIO,
      attributionControl: { compact: true },
    })
    mapRef.current = map
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'bottom-left')

    map.on('style.load', () => {
      map.setProjection({ type: 'globe' })
      addBaseLayers(map)

      map.addSource('area', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      map.addLayer({ id: 'area-fill', type: 'fill', source: 'area', paint: { 'fill-color': EMBER, 'fill-opacity': 0.08 } })
      map.addLayer({
        id: 'area-line',
        type: 'line',
        source: 'area',
        paint: { 'line-color': EMBER, 'line-width': 1.5, 'line-dasharray': [3, 2], 'line-opacity': 0.9 },
      })
      addHotspotLayers(map)
      pauseFlames.current = addMonthlyCellLayers(map)

      map.on('click', ['monthly-cells-dot', 'monthly-cells-flame'], (event) => {
        const feature = event.features?.[0]
        if (!feature || feature.geometry.type !== 'Point') return
        const days = Number(feature.properties?.cell_days ?? 0)
        new maplibregl.Popup({ offset: 12 })
          .setLngLat(feature.geometry.coordinates as [number, number])
          .setText(translate(useApp.getState().lang, 'map.monthlyCellPopup', { count: days }))
          .addTo(map)
      })
      map.on('mouseenter', ['monthly-cells-dot', 'monthly-cells-flame'], () => { map.getCanvas().style.cursor = 'pointer' })
      map.on('mouseleave', ['monthly-cells-dot', 'monthly-cells-flame'], () => { map.getCanvas().style.cursor = '' })

      readyRef.current = true
      const s = useApp.getState()
      setBasemap(map, s.basemap)
      setTerrain(map, s.terrain3d)
      syncArea()
      syncHotspots()
      syncModisCells()
    })

    // Intro spin: one turn, time-based so it runs at the same speed on 60 Hz and 120 Hz screens.
    // It stops for good when the user touches the globe or picks a place; after that
    // nothing renders unless something actually changes.
    let frame = 0
    let spinStopped = REDUCED_MOTION
    const stopSpin = () => {
      spinStopped = true
      cancelAnimationFrame(frame)
    }
    map.on('movestart', (event) => {
      if (event.originalEvent) manualCamera.current = true
    })
    map.on('mousedown', stopSpin)
    map.on('touchstart', stopSpin)
    map.on('wheel', stopSpin)
    let turned = 0
    let last = 0
    const spin = (now: number) => {
      // cap the step so a background tab (rAF paused) does not jump on return
      const step = Math.min(now - last, 100) / 1000
      last = now
      if (spinStopped || useApp.getState().place || map.getZoom() >= SPIN_MAX_ZOOM || turned >= SPIN_DEGREES) return
      const delta = Math.min(SPIN_DEG_PER_SECOND * step, SPIN_DEGREES - turned)
      turned += delta
      const c = map.getCenter()
      map.setCenter([c.lng + delta, c.lat])
      frame = requestAnimationFrame(spin)
    }
    map.once('load', () => {
      // Phones: MapLibre opens the attribution text until the first drag; fold it to its (i) button
      // right away so it does not cover the map controls under the top bar.
      if (isPhone()) container.current?.querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show')
      last = performance.now()
      if (!spinStopped) frame = requestAnimationFrame(spin)
    })

    // Replay: redraw only when the replay time changes (ReplayBar limits how often)
    const unsubscribe = useApp.subscribe((s, prev) => {
      if (s.replayTime !== prev.replayTime) syncReplay()
    })

    return () => {
      cancelAnimationFrame(frame)
      unsubscribe()
      map.remove()
      mapRef.current = null
      readyRef.current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function syncArea() {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    const { place, radiusKm } = useApp.getState()
    const src = map.getSource('area') as maplibregl.GeoJSONSource | undefined
    src?.setData(
      place
        ? { type: 'FeatureCollection', features: [circlePolygon(place.lat, place.lon, radiusKm)] }
        : { type: 'FeatureCollection', features: [] },
    )
  }

  function syncHotspots() {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    const { hotspots, dateTo } = useApp.getState()
    const pts = hotspots ?? []
    const recentFrom = new Date(dateTo).getTime() - 7 * DAY
    const src = map.getSource('hotspots') as maplibregl.GeoJSONSource | undefined
    src?.setData({
      type: 'FeatureCollection',
      features: pts.map((h) => {
        const ts = new Date(h.date_time.endsWith('Z') ? h.date_time : `${h.date_time}Z`).getTime()
        return {
          type: 'Feature',
          properties: {
            confidence: h.confidence_class,
            date_time: h.date_time,
            ts,
            recent: ts >= recentFrom,
          },
          geometry: { type: 'Point', coordinates: [h.lon, h.lat] },
        }
      }),
    })
    syncReplay()
  }

  function syncModisCells() {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    const src = map.getSource('monthly-cells') as maplibregl.GeoJSONSource | undefined
    src?.setData({ type: 'FeatureCollection', features: (useApp.getState().modisCells ?? []).map((cell) => ({
      type: 'Feature',
      properties: { cell_days: cell.cell_days, variant: Math.abs(Math.round((cell.lat + cell.lon) * 100)) % FLAME_VARIANTS },
      geometry: { type: 'Point', coordinates: [cell.lon, cell.lat] },
    })) })
  }

  function syncReplay() {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    const s = useApp.getState()
    setHotspotReplay(map, s.replayTime, replayFadeMs(s.hotspotWindow?.from ?? s.dateFrom, s.hotspotWindow?.to ?? s.dateTo))
  }

  // 2. Fly to the chosen place and place our own pulsing marker
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    markerRef.current?.remove()
    markerRef.current = null
    if (place) {
      const el = document.createElement('div')
      el.className = 'relative size-4'
      el.innerHTML =
        '<span class="absolute inset-0 rounded-full bg-[#ff6b1a]/40 animate-ping"></span>' +
        '<span class="absolute inset-[3px] rounded-full bg-[#ff6b1a] ring-2 ring-[#07090d]"></span>'
      markerRef.current = new maplibregl.Marker({ element: el }).setLngLat([place.lon, place.lat]).addTo(map)
      manualCamera.current = false
      map.flyTo({
        center: [place.lon, place.lat],
        zoom: areaZoom(useApp.getState().radiusKm),
        pitch: areaPitch(),
        bearing: areaPitch() ? -20 : 0,
        offset: areaOffset(),
        duration: 3200,
        essential: true,
      })
    } else {
      map.easeTo({ pitch: 0, bearing: 0, duration: 800 })
    }
    syncArea()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [place])

  // 3. Redraw the circle when the radius changes
  useEffect(() => {
    syncArea()
    const map = mapRef.current
    if (map && place) {
      manualCamera.current = false
      map.easeTo({ center: [place.lon, place.lat], zoom: areaZoom(radiusKm), offset: areaOffset(), duration: 400 })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [radiusKm])

  // 4. Re-center when the results panel opens or closes, the phone sheet folds,
  //    or a replay starts or ends (on phones the sheet steps aside during a replay)
  useEffect(() => {
    const map = mapRef.current
    const p = useApp.getState().place
    if (!map || !p) return
    const recenter = () => {
      if (manualCamera.current || map.isMoving()) return
      map.easeTo({ center: [p.lon, p.lat], offset: areaOffset(), duration: 450 })
    }
    // A fast response can open the drawer during flyTo. Let the zoom finish first.
    if (map.isZooming()) {
      map.once('moveend', recenter)
      return () => { map.off('moveend', recenter) }
    }
    recenter()
  }, [drawerOpen, panelCollapsed, replaying])

  // 5. Draw hotspots
  useEffect(() => {
    syncHotspots()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hotspots])

  useEffect(() => {
    pauseFlames.current?.()
    syncModisCells()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modisCells])

  // 6. Satellite / dark basemap
  useEffect(() => {
    if (mapRef.current && readyRef.current) setBasemap(mapRef.current, basemap)
  }, [basemap])

  // 7. 3D terrain on/off (also tilts or flattens the camera)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    setTerrain(map, terrain3d)
    if (useApp.getState().place) map.easeTo({ pitch: areaPitch(), duration: 600 })
  }, [terrain3d])

  // The wrapper is positioned; MapLibre's own CSS would override position on the map div itself.
  return (
    <div className="absolute inset-0">
      <div ref={container} className="h-full w-full" aria-label="Interactive globe" />
      {modisCellsWindow && (
        <div className="pointer-events-none absolute bottom-20 left-1/2 z-10 -translate-x-1/2 rounded-lg bg-ink-900/90 px-3 py-2 text-center text-xs text-fg ring-1 ring-line">
          <strong>MODIS · {modisCellsWindow.from === modisCellsWindow.to ? modisCellsWindow.from : monthName(modisCellsWindow.month, lang, 'long') + ' ' + modisCellsWindow.year}</strong>
          <span className="ml-2 text-fg-muted">
            {modisCellsLoading ? translate(lang, 'map.monthlyCellsLoading') :
              translate(lang, 'map.monthlyCellsCount', { count: modisCells?.length ?? 0 })}
            {modisCellsTruncated && ` · ${translate(lang, 'map.monthlyCellsTruncated')}`}
          </span>
        </div>
      )}
    </div>
  )
}
