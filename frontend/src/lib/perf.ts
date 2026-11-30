// Weak-hardware detection, done once at startup.
//
// On a weak or software-rendered GPU the app switches to "lite" mode:
// the map renders at 1x resolution, 3D terrain starts off and the panels
// drop the backdrop blur (the most expensive CSS effect over a WebGL map).
//
// Override for testing or on request: add ?lite=1 or ?lite=0 to the URL.
// The choice is remembered in localStorage; ?lite=auto forgets it.

const STORAGE_KEY = 'firecal-lite'

// Renderers that mean no real GPU: Chrome's SwiftShader, Mesa's llvmpipe, Windows' fallback driver.
const SOFTWARE_RENDERER = /swiftshader|llvmpipe|softpipe|software|basic render/i
// Older integrated and low-end mobile GPUs that struggle with a 3D globe plus blur.
// "Intel Iris" and Apple GPUs are deliberately not here: they handle the app fine.
const WEAK_GPU = /intel.*\b(u?hd) graphics|intel.*gma|mali-[4t]|adreno[^0-9]*[3-5]\d\d\b|powervr/i
// Browsers that hide the real renderer report these generic names.
const GENERIC_RENDERER = /^(webkit webgl|mozilla|generic renderer)$/i

/** Highest pixel ratio the map renders at; above 2x the extra sharpness is invisible but costly. */
const MAX_PIXEL_RATIO = 2

function gpuRenderer(): string | null {
  const canvas = document.createElement('canvas')
  // failIfMajorPerformanceCaveat: no context if the browser would fall back to software rendering
  const options = { failIfMajorPerformanceCaveat: true }
  const gl = (canvas.getContext('webgl2', options) ?? canvas.getContext('webgl', options)) as WebGLRenderingContext | null
  if (!gl) return null
  let name = String(gl.getParameter(gl.RENDERER))
  // Firefox gives the real (sanitized) name in RENDERER; Chrome and Safari need the debug extension.
  if (GENERIC_RENDERER.test(name)) {
    const ext = gl.getExtension('WEBGL_debug_renderer_info')
    if (ext) name = String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL))
  }
  gl.getExtension('WEBGL_lose_context')?.loseContext() // free the probe context right away
  return name
}

function weakHardware(): boolean {
  const renderer = gpuRenderer()
  if (renderer === null) return true // software rendering only, or no WebGL at all
  if (SOFTWARE_RENDERER.test(renderer) || WEAK_GPU.test(renderer)) return true
  // deviceMemory is Chromium-only; elsewhere these checks simply do not trigger
  const cores = navigator.hardwareConcurrency ?? 8
  const memoryGb = (navigator as Navigator & { deviceMemory?: number }).deviceMemory ?? 8
  return cores <= 2 || memoryGb <= 2
}

function detectLite(): boolean {
  try {
    const param = new URLSearchParams(location.search).get('lite')
    if (param === 'auto') localStorage.removeItem(STORAGE_KEY)
    else if (param === '1' || param === '0') localStorage.setItem(STORAGE_KEY, param)
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === '1' || saved === '0') return saved === '1'
  } catch {
    /* storage not available: fall through to detection */
  }
  try {
    return weakHardware()
  } catch {
    return false
  }
}

/** True on weak hardware (or when forced with ?lite=1). */
export const LITE = detectLite()

/** Pixel ratio for the map canvas. */
export const MAP_PIXEL_RATIO = LITE ? 1 : Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO)

/** True when the user asked the OS for less motion. */
export const REDUCED_MOTION = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
