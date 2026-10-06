import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  if (command === 'build' && (mode === 'production' || env.VITE_ENVIRONMENT?.toLowerCase() === 'production')) {
    // Vite compiles successfully even when browser-only config validation would
    // fail at startup. Reject an unusable production artifact before bundling.
    if (!env.VITE_API_URL?.trim()) {
      throw new Error('VITE_API_URL is required for a production dashboard build.')
    }
    let api: URL
    try {
      api = new URL(env.VITE_API_URL)
    } catch {
      throw new Error('VITE_API_URL must be an absolute HTTPS API URL for production.')
    }
    if (api.protocol !== 'https:' || api.hostname === 'localhost' || api.hostname.endsWith('.localhost')
      || /^127\./.test(api.hostname) || ['[::1]', '0.0.0.0'].includes(api.hostname)
      || api.username || api.password || api.search || api.hash) {
      throw new Error('VITE_API_URL must use HTTPS, a non-local host, and no credentials, query or fragment for production.')
    }
  }
  return {
    plugins: [react(), {
      name: 'dashboard-build-configuration',
      generateBundle() {
        this.emitFile({ type: 'asset', fileName: 'build-config.json', source: JSON.stringify({
          api_url: env.VITE_API_URL,
          environment: env.VITE_ENVIRONMENT || mode,
        }) })
      },
    }],
    build: { rollupOptions: { input: { dashboard: "index.html", checkout: "checkout.html" } } },
  }
})
