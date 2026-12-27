// The chat inside the iframe of a shop's site. The backend serves the page and names
// the shop, its site key and its domains (backend/app/widget.py).

import { useEffect, useState } from 'react'
import { ChatWidget } from './ChatWidget'
import { useConversation } from './useConversation'
import { customerOf, tokenFromMessage } from './widgetMessages'

export type Settings = { shopName: string; siteKey: string; allowedDomains: string[] }

export function WidgetChat({ settings }: { settings: Settings }) {
  const [token, setToken] = useState<string | null>(null)

  useEffect(() => {
    function receive(event: MessageEvent) {
      const found = tokenFromMessage(event, window.parent, window, settings.allowedDomains)
      if (found) setToken(found.token)
    }
    window.addEventListener('message', receive)
    // Asks for the token. This message holds nothing, so any parent may read it.
    window.parent.postMessage({ type: 'signoff:ready' }, '*')
    return () => window.removeEventListener('message', receive)
  }, [settings])

  // Another customer gets a new, empty conversation: the old one can show orders.
  return <Chat key={JSON.stringify(customerOf(token))} settings={settings} token={token} />
}

function Chat({ settings, token }: { settings: Settings; token: string | null }) {
  const chat = useConversation({
    apiUrl: '', // this page comes from the backend
    headers: {
      'X-Site-Key': settings.siteKey,
      ...(token && { Authorization: `Bearer ${token}` }),
    },
    restartOnConflict: true,
  })

  return (
    <ChatWidget
      chat={chat}
      open
      onClose={() => window.parent.postMessage({ type: 'signoff:close' }, '*')}
      shopName={settings.shopName}
      greeting={
        token
          ? 'Hi! How can I help? Ask me about our policies or one of your orders.'
          : 'Hi! How can I help? Ask me about shipping or returns.'
      }
      suggestions={[
        'What is your return policy?',
        token ? 'Can you check one of my orders?' : 'How long does shipping take?',
      ]}
    />
  )
}
