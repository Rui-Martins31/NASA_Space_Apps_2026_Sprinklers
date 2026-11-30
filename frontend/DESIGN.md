# Sprinklers: design rules

Read this before adding or changing any UI. The goal is an interface that looks like it was designed on purpose for this project, not a copy of Google Maps and not the default "AI look" (Inter font, purple gradients, soft white cards everywhere).

## Direction

A dark "operations room" look. The globe is the main element and fills the screen. Panels are dark glass floating over it. Ember orange appears only where something needs attention: fire, the selected area, the main action.

## Color tokens (defined in `src/index.css`)

| Token | Value | Use |
|---|---|---|
| `--color-ink-950` | `#07090d` | page background, space behind the globe |
| `--color-ink-900` | `#0d1117` | panel background (at 82% opacity, with blur) |
| `--color-ink-800` | `#161b23` | inputs, cards inside panels |
| `--color-ink-700` | `#232a35` | hover states, dividers |
| `--color-line` | `rgb(255 255 255 / 0.08)` | hairline borders (never solid grey borders) |
| `--color-fg` | `#e8ecf2` | main text |
| `--color-fg-muted` | `#8b95a5` | labels, secondary text |
| `--color-ember-500` | `#ff6b1a` | accent: main buttons, selected region, hotspots |
| `--color-ember-300` | `#ffa366` | accent text on dark backgrounds |
| `--color-cool-400` | `#5ba4ff` | values below normal (anomalies) |

Data colors: the calendar uses **cividis**, which is color-blind safe and does not compete with the ember accent. Above or below normal uses ember vs cool blue, never red vs green.

## Type

- **Space Grotesk**: titles and place names.
- **IBM Plex Sans**: body text and labels.
- **IBM Plex Mono**: every number, coordinate and date. Numbers line up and the app reads as a technical tool.
- No Inter and no Roboto.

## Shape and depth

- Radius: 14px for panels, 10px for inputs and buttons, 6px for small chips.
- Depth comes from a soft shadow plus a 1px inner light line at the top of panels, not from solid borders.
- Panels float 16px away from the screen edges. Nothing is docked edge to edge like Maps.

## Motion (following Emil Kowalski's rules)

- Elements entering: `ease-out`, 180–240 ms. Elements leaving: faster, around 150 ms.
- Animate only `transform` and `opacity`.
- Only animate what explains a change (a panel opening, a number updating). No fade-in on everything.
- Respect `prefers-reduced-motion`.
- The map must be able to go idle: no per-frame map animation. The globe spins once on load, then only redraws when something changes. Data-driven paint properties and filters re-tile the whole source in MapLibre, so never change them every frame (the replay updates them about 12 times a second).

## Phone layout (below 640px, Tailwind `sm`)

Use `max-sm:` classes, or `useIsPhone()` from `src/lib/responsive.ts` when code needs it.

- Top bar: search plus the menu button. The language switch moves into the menu.
- The map switches (Map / Satellite / 3D) and the attribution (i) sit under the top bar. The zoom buttons are hidden, since pinch replaces them.
- The area panel is a bottom sheet that folds to its header. Its main button stays pinned to the bottom of the sheet.
- The results panel is a full-width sheet below the top bar. While it is open, or a replay runs, the area sheet steps aside.
- No hover on touch: the first tap on a calendar month shows its numbers, and a second tap shows it on the map.
- Inputs and selects use 16px text on phones, otherwise iOS Safari zooms the page when they are focused.

## Performance and lite mode

`src/lib/perf.ts` checks the GPU once at startup. On weak or software-rendered GPUs it turns on lite mode: the map renders at 1x pixel ratio, 3D terrain starts off, and `.glass` panels lose the backdrop blur and become near-solid (`.lite .glass` in `src/index.css`). The blur over a live WebGL map is the most expensive effect outside Safari. To force a mode, add `?lite=1` or `?lite=0` to the URL (this is remembered); `?lite=auto` goes back to detection.

## Components: use the library, do not hand-roll

| Need | Library |
|---|---|
| Place search (Ctrl+K palette) | `cmdk` + Photon geocoder |
| Popovers, menus, slider | `@base-ui/react` |
| Results panel slide-in | `motion` |
| Bottom sheet on mobile (later) | `vaul` |
| Toasts | `sonner` |
| Animated numbers | `@number-flow/react` |
| Charts | `recharts` (calendar heatmap is our own CSS grid) |
| Icons | `@phosphor-icons/react` (never Material icons) |
| State | `zustand` |

## Copy

UI text is in English, short and concrete ("Analyze area", not "Let's explore your region!"). Units are always shown (km, hotspots).
