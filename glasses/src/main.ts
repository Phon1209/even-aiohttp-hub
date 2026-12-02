import {
  waitForEvenAppBridge,
  TextContainerProperty,
  CreateStartUpPageContainer,
  TextContainerUpgrade,
  OsEventTypeList,
} from '@evenrealities/even_hub_sdk'
import { mountUi, setStatus, setText, logInput } from './ui'

// Protocol: ../PROTOCOL.md section 2.
// In dev mode the page is served by Vite on the same laptop as the hub, so the page's own
// host is the hub's address (localhost in the simulator, the LAN IP from the QR code on a
// phone). Set VITE_RELAY_URL only when the hub runs somewhere else, or for a packed .ehpk.
const RELAY_URL = import.meta.env.VITE_RELAY_URL || `ws://${location.hostname || 'localhost'}:8790`
const RECONNECT_MS = 2000
const MAX_CHARS = 400 // about one full 576×288 screen
const OFFLINE_MARK = '· offline ·\n'
// 4 lines (~27 px each) in the bottom-right corner. Too short and the firmware draws a scroll bar.
const CORNER = { x: 400, y: 168, w: 176, h: 120 }
const CORNER_MAX_CHARS = 80

mountUi(RELAY_URL)

const bridge = await waitForEvenAppBridge()

const created = await bridge.createStartUpPageContainer(
  new CreateStartUpPageContainer({
    containerTotalNum: 2,
    textObject: [
      new TextContainerProperty({
        xPosition: 0,
        yPosition: 0,
        width: 576,
        height: 288,
        borderWidth: 0,
        borderColor: 5,
        paddingLength: 4,
        containerID: 1,
        containerName: 'main',
        content: 'Connecting…',
        isEventCapture: 1,
      }),
      // Bottom-right corner box (the hub's button legend). It sits on top of the main
      // container, which the hub keeps clear there (≤ 7 lines, short status line).
      new TextContainerProperty({
        xPosition: CORNER.x,
        yPosition: CORNER.y,
        width: CORNER.w,
        height: CORNER.h,
        borderWidth: 0,
        borderColor: 5,
        paddingLength: 0,
        containerID: 2,
        containerName: 'corner',
        content: '',
        isEventCapture: 0,
      }),
    ],
  }),
)
if (created !== 0) console.error('createStartUpPageContainer failed:', created)

// ---- Glasses display ------------------------------------------------------

let lastText = 'Connecting…' // last text from the hub; kept while offline
let lastCorner = ''
let online = false

// One entry per glasses container: what it should show and what it shows now.
const boxes = [
  { id: 1, name: 'main', wanted: lastText, shown: lastText },
  { id: 2, name: 'corner', wanted: '', shown: '' },
]
let timer: number | null = null
let writing = false
let ackSeq = 0 // newest hub message not yet confirmed as written to the glasses

function render() {
  const body = lastText.slice(0, MAX_CHARS)
  boxes[0].wanted = online ? body : OFFLINE_MARK + body.slice(0, MAX_CHARS - OFFLINE_MARK.length)
  boxes[1].wanted = lastCorner.slice(0, CORNER_MAX_CHARS)
  setText(lastCorner ? `${lastText}\n\n[corner]\n${lastCorner}` : lastText)
  if (timer === null) timer = window.setTimeout(flush, 80) // debounce: BLE writes are slow
}

// Writes one at a time; if something changed during a write, writes again.
async function flush() {
  timer = null
  if (writing) return
  writing = true
  try {
    for (let box = boxes.find(b => b.wanted !== b.shown); box; box = boxes.find(b => b.wanted !== b.shown)) {
      const next = box.wanted
      await bridge.textContainerUpgrade(
        new TextContainerUpgrade({ containerID: box.id, containerName: box.name, content: next }),
      )
      box.shown = next
    }
    // Everything the hub sent is now on the glasses: confirm it (the hub's health check uses this).
    if (ackSeq) {
      send({ type: 'ack', seq: ackSeq })
      ackSeq = 0
    }
  } catch (err) {
    console.error('textContainerUpgrade failed:', err)
  } finally {
    writing = false
  }
}

// ---- Hub WebSocket --------------------------------------------------------

let ws: WebSocket | null = null
let closing = false

function connect() {
  if (closing) return
  setStatus('connecting', `Connecting to ${RELAY_URL}`)
  const sock = new WebSocket(RELAY_URL)
  ws = sock

  sock.onopen = () => {
    online = true
    setStatus('online', `Connected to ${RELAY_URL}`)
    send({ type: 'hello', app: 'g2-hub' })
    console.log('[g2-hub] connected', RELAY_URL)
    render()
  }

  sock.onmessage = e => {
    let msg: { type?: string; text?: unknown; corner?: unknown; seq?: unknown }
    try {
      msg = JSON.parse(String(e.data))
    } catch {
      console.warn('[g2-hub] non-JSON message ignored')
      return
    }
    if (msg.type === 'text' && typeof msg.text === 'string') {
      lastText = msg.text
      if (typeof msg.seq === 'number') ackSeq = msg.seq
      if (typeof msg.corner === 'string') lastCorner = msg.corner
      console.log('[g2-hub] text', JSON.stringify(msg.text.slice(0, 60)))
      render()
    }
  }

  // onerror is always followed by onclose, so reconnect only there.
  sock.onclose = () => {
    if (ws !== sock) return
    ws = null
    if (online) console.log('[g2-hub] disconnected')
    online = false
    if (closing) return
    setStatus('offline', `Offline, retrying every ${RECONNECT_MS / 1000} s`)
    render()
    window.setTimeout(connect, RECONNECT_MS)
  }
}

function send(msg: object) {
  if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg))
}

function sendInput(key: 'tap' | 'up' | 'down') {
  logInput(key)
  console.log('[g2-hub] input', key)
  send({ type: 'input', key })
}

connect()

// ---- Glasses input --------------------------------------------------------

// CLICK_EVENT is 0 and protobuf drops zero values, so a tap arrives with
// eventType undefined. Resolve the default only when the envelope exists.
function eventTypeOf(envelope?: { eventType?: OsEventTypeList }): OsEventTypeList | null {
  if (!envelope) return null
  return envelope.eventType ?? OsEventTypeList.CLICK_EVENT
}

function cleanup() {
  if (closing) return
  closing = true
  ws?.close()
  unsubscribe()
}

const unsubscribe = bridge.onEvenHubEvent(event => {
  const sys = eventTypeOf(event.sysEvent)
  const text = eventTypeOf(event.textEvent)
  const is = (t: OsEventTypeList) => sys === t || text === t

  // Double-tap first, so the user can always leave the app.
  if (is(OsEventTypeList.DOUBLE_CLICK_EVENT)) {
    bridge.shutDownPageContainer(1)
    return
  }
  if (is(OsEventTypeList.CLICK_EVENT)) return sendInput('tap')
  if (is(OsEventTypeList.SCROLL_TOP_EVENT)) return sendInput('up')
  if (is(OsEventTypeList.SCROLL_BOTTOM_EVENT)) return sendInput('down')
  if (sys === OsEventTypeList.SYSTEM_EXIT_EVENT || sys === OsEventTypeList.ABNORMAL_EXIT_EVENT) cleanup()
})

window.addEventListener('beforeunload', cleanup)
console.log('[g2-hub] ready')
