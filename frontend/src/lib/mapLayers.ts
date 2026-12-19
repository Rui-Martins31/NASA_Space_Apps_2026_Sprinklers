// Extra map layers on top of the CARTO basemap: terrain, hillshade,
// 3D buildings, satellite imagery, and the hotspots.
import { addFlameImages } from './flames'
import type * as maplibregl from 'maplibre-gl'

export const EMBER = '#ff6b1a'

// Elevation tiles (Terrarium encoding), free on AWS Open Data, no key.
const DEM_TILES = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'
// Buildings with heights (OpenMapTiles schema), OpenFreeMap, free, no key.
const BUILDINGS_TILEJSON = 'https://tiles.openfreemap.org/planet'
// Sentinel-2 cloudless mosaic by EOX, free for non-commercial use with attribution.
const SATELLITE_TILES = 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg'

export const TERRAIN_EXAGGERATION = 1.4

const DAY = 86_400_000
/** How long a hotspot stays visible during a replay: ~1/40 of the period, at least 3 days. */
export function replayFadeMs(dateFrom: string, dateTo: string) {
  const span = new Date(dateTo).getTime() - new Date(dateFrom).getTime()
  return Math.max(3 * DAY, span / 40)
}

/** First label layer of the basemap: our ground layers go underneath it. */
function firstSymbolLayer(map: maplibregl.Map) {
  return map.getStyle().layers.find((l) => l.type === 'symbol')?.id
}

export function addBaseLayers(map: maplibregl.Map) {
  const beforeLabels = firstSymbolLayer(map)

  // Satellite imagery (hidden until the user switches to it)
  map.addSource('satellite', {
    type: 'raster',
    tiles: [SATELLITE_TILES],
    tileSize: 256,
    maxzoom: 14,
    attribution:
      '<a href="https://s2maps.eu" target="_blank">Sentinel-2 cloudless</a> by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2024)',
  })
  map.addLayer(
    {
      id: 'satellite',
      type: 'raster',
      source: 'satellite',
      layout: { visibility: 'none' },
      paint: { 'raster-brightness-max': 0.85, 'raster-saturation': -0.1 },
    },
    beforeLabels,
  )

  // Terrain and hillshade use separate sources (recommended by MapLibre).
  const dem = {
    type: 'raster-dem' as const,
    tiles: [DEM_TILES],
    encoding: 'terrarium' as const,
    tileSize: 256,
    maxzoom: 15,
  }
  map.addSource('dem-terrain', { ...dem, attribution: 'Elevation: Mapzen Terrain Tiles (AWS Open Data)' })
  map.addSource('dem-hillshade', dem)
  map.addLayer(
    {
      id: 'hillshade',
      type: 'hillshade',
      source: 'dem-hillshade',
      paint: {
        'hillshade-exaggeration': 0.45,
        'hillshade-shadow-color': '#000000',
        'hillshade-highlight-color': '#3a4558',
        'hillshade-accent-color': '#000000',
      },
    },
    beforeLabels,
  )

  // 3D buildings, visible when zoomed in to street level
  map.addSource('buildings', { type: 'vector', url: BUILDINGS_TILEJSON })
  map.addLayer(
    {
      id: 'buildings-3d',
      type: 'fill-extrusion',
      source: 'buildings',
      'source-layer': 'building',
      minzoom: 13,
      paint: {
        'fill-extrusion-color': ['interpolate', ['linear'], ['coalesce', ['get', 'render_height'], 6], 0, '#1d2430', 40, '#2c3646'],
        'fill-extrusion-height': ['interpolate', ['linear'], ['zoom'], 13, 0, 14.5, ['coalesce', ['get', 'render_height'], 6]],
        'fill-extrusion-base': ['coalesce', ['get', 'render_min_height'], 0],
        'fill-extrusion-opacity': 0.85,
      },
    },
    beforeLabels,
  )
}

export function setBasemap(map: maplibregl.Map, kind: 'dark' | 'satellite') {
  if (!map.getLayer('satellite')) return
  map.setLayoutProperty('satellite', 'visibility', kind === 'satellite' ? 'visible' : 'none')
  map.setPaintProperty('hillshade', 'hillshade-exaggeration', kind === 'satellite' ? 0.25 : 0.45)
}

export function setTerrain(map: maplibregl.Map, on: boolean) {
  if (!map.getSource('dem-terrain')) return
  map.setTerrain(on ? { source: 'dem-terrain', exaggeration: TERRAIN_EXAGGERATION } : null)
  map.setLayoutProperty('buildings-3d', 'visibility', on ? 'visible' : 'none')
}

// Hotspots are drawn with static styles: no per-frame animation.
// Changing a data-driven paint property or filter makes MapLibre re-tile the
// whole GeoJSON source, so these only change when the replay moves.

/** Glow radius by zoom, larger for "hot" hotspots. */
function glowRadius(hot: maplibregl.ExpressionSpecification): maplibregl.ExpressionSpecification {
  return ['interpolate', ['linear'], ['zoom'], 3, ['case', hot, 4.5, 3], 10, ['case', hot, 13, 8], 15, ['case', hot, 22, 14]]
}
/** Outside a replay, "hot" means detected in the last 7 days of the period. */
const RECENT: maplibregl.ExpressionSpecification = ['==', ['get', 'recent'], true]
const GLOW_OPACITY = (hot: maplibregl.ExpressionSpecification): maplibregl.ExpressionSpecification => ['case', hot, 0.55, 0.28]

export function addHotspotLayers(map: maplibregl.Map) {
  map.addSource('hotspots', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
  // soft glow underneath, sharp core on top
  map.addLayer({
    id: 'hotspots-glow',
    type: 'circle',
    source: 'hotspots',
    paint: {
      'circle-color': EMBER,
      'circle-blur': 1,
      'circle-pitch-alignment': 'map',
      'circle-radius': glowRadius(RECENT),
      'circle-opacity': GLOW_OPACITY(RECENT),
    },
  })
  map.addLayer({
    id: 'hotspots-dot',
    type: 'circle',
    source: 'hotspots',
    paint: {
      'circle-color': ['match', ['get', 'confidence'], 'low', '#ffb070', 'high', '#ff3d00', EMBER],
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 3, 1.2, 10, 3.2, 15, 5],
      'circle-pitch-alignment': 'map',
    },
  })
}

/** Monthly MODIS grid cells. These dots are aggregated cell-days, not fire detections. */
export function addMonthlyCellLayers(map: maplibregl.Map) {
  const pause = addFlameImages(map)
  map.addSource('monthly-cells', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
  const radius: maplibregl.ExpressionSpecification =
    ['interpolate', ['linear'], ['zoom'], 3, 1.2, 10, 3.2, 15, 5]
  map.addLayer({
    id: 'monthly-cells-glow', type: 'circle', source: 'monthly-cells',
    paint: { 'circle-color': EMBER, 'circle-radius': glowRadius(['>', ['get', 'cell_days'], 1]),
      'circle-blur': 1, 'circle-opacity': 0.35, 'circle-pitch-alignment': 'map' },
  })
  map.addLayer({
    id: 'monthly-cells-dot', type: 'circle', source: 'monthly-cells',
    paint: { 'circle-color': ['interpolate', ['linear'], ['get', 'cell_days'],
      1, EMBER, 10, '#ffb347', 25, '#ffe45c'],
      'circle-radius': radius, 'circle-opacity': 0.9,

      'circle-pitch-alignment': 'map' },
  })
  map.addLayer({
    id: 'monthly-cells-flame', type: 'symbol', source: 'monthly-cells',
    minzoom: 6,
    paint: { 'icon-opacity': ['interpolate', ['linear'], ['zoom'], 6, 0, 6.25, 1] },
    layout: {
      'icon-image': ['concat', 'flame-', ['to-string', ['get', 'variant']]],
      'icon-size': ['interpolate', ['linear'], ['zoom'], 6, 0.27, 9, 0.42, 12, 0.7, 15, 1.1],
      'icon-anchor': 'bottom', 'icon-padding': 0,
      'icon-pitch-alignment': 'viewport', 'icon-rotation-alignment': 'viewport',
      'icon-ignore-placement': true,
      'symbol-sort-key': ['-', 0, ['get', 'cell_days']],
    },
  })
  return pause
}

/**
 * Replay: show only hotspots detected up to `replayTime`; each one appears at
 * full strength and fades over `fadeMs`. `replayTime === null` restores the
 * normal view. Each call re-tiles the hotspot source, so callers keep it to a
 * few times per second.
 */
export function setHotspotReplay(map: maplibregl.Map, replayTime: number | null, fadeMs: number) {
  if (!map.getLayer('hotspots-glow')) return
  const layers = ['hotspots-glow', 'hotspots-dot']

  if (replayTime === null) {
    map.setPaintProperty('hotspots-glow', 'circle-radius', glowRadius(RECENT))
    map.setPaintProperty('hotspots-glow', 'circle-opacity', GLOW_OPACITY(RECENT))
    map.setPaintProperty('hotspots-dot', 'circle-opacity', 1)
    for (const id of layers) map.setFilter(id, null)
    return
  }

  const age: maplibregl.ExpressionSpecification = ['-', replayTime, ['get', 'ts']]
  const hot: maplibregl.ExpressionSpecification = ['<', age, fadeMs * 0.25]
  // fully visible when it starts, fading out as it gets older
  const fade: maplibregl.ExpressionSpecification = ['interpolate', ['linear'], age, 0, 1, fadeMs, 0.12]

  map.setPaintProperty('hotspots-glow', 'circle-radius', glowRadius(hot))
  map.setPaintProperty('hotspots-glow', 'circle-opacity', ['*', fade, GLOW_OPACITY(hot)])
  map.setPaintProperty('hotspots-dot', 'circle-opacity', fade)
  for (const id of layers) map.setFilter(id, ['<=', ['get', 'ts'], replayTime])
}
