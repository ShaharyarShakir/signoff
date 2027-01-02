import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// The widget's page comes from the backend and links to these two names. The build
// writes them, and the dev server answers them with the sources.
const widgetInDev: Record<string, string> = {
  '/widget-app.js': '/src/widget.tsx',
  '/widget-app.css': '/src/index.css',
}

const widgetFiles: Plugin = {
  name: 'widget-files',
  enforce: 'post', // after Vite has written the stylesheets
  configureServer(server) {
    server.middlewares.use((request, _response, next) => {
      // Without Node's types, which this project does not install, `url` is unknown.
      const target = request as { url?: string }
      target.url = widgetInDev[target.url ?? ''] ?? target.url
      next()
    })
  },
  // The stylesheets have a hash in their name, so copy them all to one fixed name.
  generateBundle(_options, bundle) {
    const styles = Object.values(bundle).flatMap((file) =>
      file.type === 'asset' && file.fileName.endsWith('.css') ? [String(file.source)] : [],
    )
    if (styles.length === 0) this.error('There is no stylesheet for the widget')
    this.emitFile({ type: 'asset', fileName: 'widget-app.css', source: styles.join('\n') })
  },
}

export default defineConfig({
  plugins: [react(), tailwindcss(), widgetFiles],
  build: {
    rolldownOptions: {
      input: { main: 'index.html', widget: 'src/widget.tsx' },
      output: {
        entryFileNames: (chunk) =>
          chunk.name === 'widget' ? 'widget-app.js' : 'assets/[name]-[hash].js',
      },
    },
  },
  // Fail if the port is taken: the backend's CORS rule names this exact port.
  server: {
    port: 5173,
    strictPort: true,
    // The same rule as in netlify.toml.
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})
