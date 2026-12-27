// Adds the signoff chat to a shop's site:
//   <script src="https://.../widget.js" data-site-key="pk_..."></script>
//
// For a signed-in customer, the shop's page passes a token that its server signed:
//   window.signoff.setCustomerToken(token)   // null after a sign-out
// A token lives 15 minutes at most, so pass a new one before it ends.
;(() => {
  const script = document.currentScript
  const siteKey = script && script.dataset.siteKey
  if (!siteKey || window.signoff) return
  // The server of this script also serves the chat page. Only it gets the token.
  const backend = new URL(script.src).origin

  let token = null
  let ready = false // the page in the iframe listens
  let frame
  let button

  function sendToken() {
    if (ready) frame.contentWindow.postMessage({ type: 'signoff:token', token }, backend)
  }

  window.signoff = {
    setCustomerToken(value) {
      token = typeof value === 'string' && value ? value : null
      sendToken()
    },
  }

  function show(open) {
    frame.style.display = open ? 'block' : 'none'
    button.style.display = open ? 'none' : 'block'
    button.setAttribute('aria-expanded', String(open))
    if (open) frame.focus()
    else button.focus()
  }

  window.addEventListener('message', (event) => {
    if (!frame || event.source !== frame.contentWindow || event.origin !== backend) return
    if (event.data?.type === 'signoff:ready') {
      ready = true
      sendToken()
    } else if (event.data?.type === 'signoff:close') {
      show(false)
    }
  })

  function add() {
    frame = document.createElement('iframe')
    frame.title = 'Support chat'
    frame.src = `${backend}/widget?site_key=${encodeURIComponent(siteKey)}`
    Object.assign(frame.style, {
      display: 'none',
      position: 'fixed',
      right: '16px',
      bottom: '16px',
      width: 'min(384px, calc(100vw - 32px))',
      height: 'min(640px, calc(100vh - 32px))',
      border: '0',
      borderRadius: '16px',
      boxShadow: '0 8px 30px rgb(0 0 0 / 0.2)',
      background: '#fff',
      zIndex: '2147483647',
    })

    button = document.createElement('button')
    button.type = 'button'
    button.textContent = 'Chat with support'
    button.setAttribute('aria-expanded', 'false')
    Object.assign(button.style, {
      position: 'fixed',
      right: '16px',
      bottom: '16px',
      padding: '14px 20px',
      border: '0',
      borderRadius: '999px',
      background: '#2b2b28',
      color: '#fff',
      font: '600 15px system-ui, sans-serif',
      cursor: 'pointer',
      zIndex: '2147483647',
    })
    button.addEventListener('click', () => show(true))
    document.body.append(frame, button)
  }

  if (document.body) add()
  else document.addEventListener('DOMContentLoaded', add)
})()
