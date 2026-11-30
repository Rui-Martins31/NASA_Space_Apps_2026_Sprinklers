import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig, loadEnv } from 'vite'

// The frontend calls /api/... and Vite forwards it to the backend,
// so the browser never talks to port 8080 directly (no CORS setup needed).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  return {
    plugins: [react(), tailwindcss()],
    build: {
      rolldownOptions: {
        output: {
          // MapLibre is most of the first download and changes far less often than
          // the app, so a separate chunk stays cached across deploys.
          codeSplitting: { groups: [{ name: 'maplibre', test: /node_modules[\\/]maplibre-gl/ }] },
        },
      },
    },
    server: {
      // the metrics catalog is read from ../spec/metricas_modis_viirs.csv (outside frontend/)
      fs: { allow: ['..'] },
      proxy: {
        '/api': {
          target: env.VITE_API_TARGET || 'http://127.0.0.1:8080',
          changeOrigin: true,
        },
      },
    },
  }
})
