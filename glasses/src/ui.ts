// Phone-side page: connection status, the last text from the hub, recent inputs.

type Status = 'connecting' | 'online' | 'offline'

let statusEl: HTMLDivElement
let textEl: HTMLPreElement
let inputsEl: HTMLDivElement
const recent: string[] = []

export function mountUi(relayUrl: string) {
  const app = document.querySelector<HTMLDivElement>('#app')!
  app.innerHTML = `
    <main class="panel">
      <header>
        <h1>G2 Hub</h1>
        <div id="status" class="status status-connecting">Connecting…</div>
      </header>
      <div class="label">Hub</div>
      <code class="url"></code>
      <div class="label">On the glasses</div>
      <pre id="text" class="text">Connecting…</pre>
      <div class="label">Sent from the glasses</div>
      <div id="inputs" class="inputs">Nothing yet</div>
      <footer>Tap or swipe on the glasses to send input · double-tap to exit.</footer>
    </main>
  `
  app.querySelector('.url')!.textContent = relayUrl
  statusEl = app.querySelector<HTMLDivElement>('#status')!
  textEl = app.querySelector<HTMLPreElement>('#text')!
  inputsEl = app.querySelector<HTMLDivElement>('#inputs')!
  injectStyles()
}

export function setStatus(kind: Status, title: string) {
  statusEl.className = `status status-${kind}`
  statusEl.textContent = kind === 'online' ? 'Connected' : kind === 'offline' ? 'Offline' : 'Connecting…'
  statusEl.title = title
}

export function setText(text: string) {
  textEl.textContent = text
}

export function logInput(key: string) {
  const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  recent.unshift(`${time}  ${key}`)
  recent.length = Math.min(recent.length, 5)
  inputsEl.textContent = recent.join('\n')
}

function injectStyles() {
  // ER brand dark-theme surfaces + OS green / signal red, as in glasses-app.
  const css = `
    :root { color-scheme: dark; }
    html, body { background: #232323; color: #E5E5E5;
      font: 16px/1.4 -apple-system, BlinkMacSystemFont, 'Helvetica Neue', system-ui, sans-serif; }
    #app { display: flex; min-height: 100%; }
    .panel { display: flex; flex-direction: column; gap: 8px;
      width: 100%; max-width: 640px; margin: 0 auto; padding: 24px; box-sizing: border-box; }
    header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
    h1 { font-size: 18px; font-weight: 600; margin: 0; letter-spacing: 0.02em; }
    .status { font-size: 12px; padding: 4px 10px; border-radius: 999px;
      border: 1px solid transparent; letter-spacing: 0.04em; text-transform: uppercase; }
    .status-connecting { color: #A7A7A7; border-color: #3E3E3E; }
    .status-online  { color: #3CFA44; border-color: #3CFA44; background: rgba(60,250,68,0.08); }
    .status-offline { color: #FF453A; border-color: #FF453A; background: rgba(255,69,58,0.08); }
    .label { font-size: 12px; color: #919191; text-transform: uppercase; letter-spacing: 0.04em; margin-top: 8px; }
    .url { font-size: 13px; color: #C7C7C7; word-break: break-all; }
    .text, .inputs { margin: 0; background: #2E2E2E; border: 1px solid #3E3E3E; border-radius: 12px;
      padding: 16px; white-space: pre-wrap; word-break: break-word; }
    .text { min-height: 120px; font: 16px/1.5 ui-monospace, Menlo, Consolas, monospace; color: #3CFA44; }
    .inputs { font: 13px/1.5 ui-monospace, Menlo, Consolas, monospace; color: #C7C7C7; }
    footer { font-size: 12px; color: #7B7B7B; text-align: center; margin-top: 8px; }
  `
  const style = document.createElement('style')
  style.textContent = css
  document.head.appendChild(style)
}
