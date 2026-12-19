// Animated flame icons drawn on a canvas, used for hotspots when zoomed in.
// There are FLAME_VARIANTS images, each flickering with a different timing,
// and every hotspot uses one of them, so neighbouring flames never move in sync.
import type * as maplibregl from 'maplibre-gl'

export const FLAME_VARIANTS = 4
const SIZE = 96 // canvas pixels; shown at half size on screen (pixelRatio 2)

import { LITE, REDUCED_MOTION } from './perf'

function drawFlame(ctx: CanvasRenderingContext2D, t: number) {
  const s = SIZE
  ctx.clearRect(0, 0, s, s)

  // flicker: height, sway of the tip and width all change slightly over time
  const h = 0.62 + 0.08 * Math.sin(t * 9.1) + 0.05 * Math.sin(t * 15.7 + 1.3)
  const sway = 0.06 * Math.sin(t * 6.3) + 0.03 * Math.sin(t * 13.9 + 0.7)
  const w = 0.24 + 0.025 * Math.sin(t * 11.3 + 2.1)

  const baseY = s * 0.92
  const cx = s / 2

  // soft glow behind the flame
  const glow = ctx.createRadialGradient(cx, baseY - s * 0.18, 2, cx, baseY - s * 0.18, s * 0.42)
  glow.addColorStop(0, 'rgba(255,140,40,0.55)')
  glow.addColorStop(1, 'rgba(255,90,20,0)')
  ctx.fillStyle = glow
  ctx.fillRect(0, 0, s, s)

  // three nested tongues of fire: red outside, orange, yellow core
  const layers: [number, number, string, string][] = [
    [1, 1, '#ff3d00', '#ff7a1a'],
    [0.72, 0.78, '#ff7a1a', '#ffb347'],
    [0.42, 0.52, '#ffd166', '#fff4c2'],
  ]
  for (const [ls, lh, c1, c2] of layers) {
    const fw = s * w * ls
    const fh = s * h * lh
    const tipX = cx + s * sway * lh
    const tipY = baseY - fh
    const g = ctx.createLinearGradient(0, baseY, 0, tipY)
    g.addColorStop(0, c2)
    g.addColorStop(1, c1)
    ctx.fillStyle = g
    ctx.beginPath()
    ctx.moveTo(cx - fw, baseY - fh * 0.12)
    ctx.bezierCurveTo(cx - fw * 1.05, baseY - fh * 0.55, tipX - fw * 0.35, tipY + fh * 0.25, tipX, tipY)
    ctx.bezierCurveTo(tipX + fw * 0.35, tipY + fh * 0.25, cx + fw * 1.05, baseY - fh * 0.55, cx + fw, baseY - fh * 0.12)
    ctx.bezierCurveTo(cx + fw * 0.8, baseY + fh * 0.04, cx - fw * 0.8, baseY + fh * 0.04, cx - fw, baseY - fh * 0.12)
    ctx.fill()
  }
}

// All markers share a small loop. Only the idle timer advances it, so camera
// frames never draw canvases or upload new flame textures during gestures.
const FRAME_COUNT = 24
export function addFlameImages(map: maplibregl.Map) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = SIZE
  const ctx = canvas.getContext('2d', { willReadFrequently: true })!
  const frames = new Map<number, Uint8ClampedArray>()
  function pixels(index: number) {
    const cached = frames.get(index)
    if (cached) return cached
    drawFlame(ctx, index / 12)
    const data = ctx.getImageData(0, 0, SIZE, SIZE).data
    frames.set(index, data)
    return data
  }
  let tick = 0
  for (let i = 0; i < FLAME_VARIANTS; i++) {
    const offset = (i * FRAME_COUNT) / FLAME_VARIANTS
    let previous = offset
    const image = {
      width: SIZE, height: SIZE, data: pixels(offset),
      render() {
        const next = (tick + offset) % FRAME_COUNT
        if (previous === next || map.isMoving()) return false
        previous = next
        image.data = pixels(next)
        return true
      },
    }
    map.addImage(`flame-${i}`, image, { pixelRatio: 2 })
  }
  if (LITE || REDUCED_MOTION) return
  let timer: number | undefined
  function pause() {
    window.clearInterval(timer)
    timer = undefined
  }
  function resume() {
    pause()
    if (document.hidden || map.isMoving() || map.getZoom() < 6 ||
        !map.getLayer('monthly-cells-flame') ||
        !map.queryRenderedFeatures({ layers: ['monthly-cells-flame'] }).length) return
    timer = window.setInterval(() => {
      tick = (tick + 1) % FRAME_COUNT
      map.triggerRepaint()
    }, 1000 / 12)
  }
  // Check visibility once after tiles settle, never on every render.
  const onIdle = () => { if (timer === undefined) resume() }
  map.on('movestart', pause)
  map.on('idle', onIdle)
  document.addEventListener('visibilitychange', resume)
  map.once('remove', () => {
    pause()
    document.removeEventListener('visibilitychange', resume)
  })
  return pause
}
