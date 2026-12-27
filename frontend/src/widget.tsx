// The entry of the widget's page. The build keeps its name, widget-app.js, because the
// backend's page links to it, and to a copy of the styles in widget-app.css.
import '@vitejs/plugin-react/preamble' // first: the dev server needs it, the build drops it
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { WidgetChat, type Settings } from './WidgetChat'

const root = document.getElementById('root')!
const settings: Settings = {
  shopName: root.dataset.shopName!,
  siteKey: root.dataset.siteKey!,
  allowedDomains: root.dataset.allowedDomains!.split(' ').filter(Boolean),
}

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={new QueryClient()}>
      <WidgetChat settings={settings} />
    </QueryClientProvider>
  </StrictMode>,
)
