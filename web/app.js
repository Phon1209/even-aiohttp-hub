// Control page: renders the hub state pushed over /ws/web and sends commands over REST.
// All text goes through textContent (never innerHTML), so task/notepad text cannot inject markup.
'use strict';

const $ = (id) => document.getElementById(id);
const api = (path, method = 'GET', body) =>
  fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined })
    .then((r) => r.json().catch(() => ({})));

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') el.className = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const kid of kids.flat()) el.append(kid instanceof Node ? kid : document.createTextNode(String(kid ?? '')));
  return el;
}

let state = null;
let ws = null;

function connect() {
  ws = new WebSocket(`ws://${location.host}/ws/web`);
  ws.onopen = () => setConn(true);
  ws.onmessage = (e) => { state = JSON.parse(e.data); render(); };
  ws.onclose = () => { setConn(false); setTimeout(connect, 2000); };
}

function setConn(ok) {
  const c = $('conn');
  c.textContent = ok ? 'connected' : 'hub unreachable, retrying…';
  c.className = 'pill ' + (ok ? 'ok' : 'bad');
}

const ICON = { ok: 'ready', warn: 'check', fail: 'missing', na: 'off' };

function itemRow(i) {
  return h('div', { class: 'item' },
    h('div', { class: 'dot ' + i.state }),
    h('div', {},
      h('div', {}, i.label + (i.optional ? ' (optional)' : ''), ' — ', h('b', {}, ICON[i.state])),
      h('div', { class: 'detail' }, i.detail),
      (i.state === 'warn' || i.state === 'fail') ? h('div', { class: 'hint' }, i.hint) : ''));
}

function render() {
  if (!state) return;
  const s = state;

  // alerts
  $('alerts').replaceChildren(...s.alerts.map((a) => h('div', { class: 'alert' }, '⚠ ' + a)));

  // mode buttons
  $('modes').replaceChildren(...s.modes.map((m) => h('button',
    { class: 'mode-btn' + (m.id === s.mode ? ' active' : ''), onclick: () => api('/api/mode', 'POST', { mode: m.id }) },
    h('span', {}, m.title), h('small', {}, m.summary + '  [' + m.status + ']'))));
  $('menu-btn').textContent = s.menu_open ? 'Close menu on glasses' : 'Open menu on glasses';
  $('menu-btn').onclick = () => api('/api/menu?open=' + (s.menu_open ? 0 : 1), 'POST');

  // glasses mirror
  $('screen').textContent = s.screen.text;
  $('corner').textContent = s.screen.corner;
  $('last-input').textContent = s.last_input + `  ·  glasses: ${s.glasses}, web pages: ${s.web}`;

  // equipment for the active mode
  const active = s.modes.find((m) => m.id === s.mode);
  $('eq-mode').textContent = active.title;
  $('equipment').replaceChildren(...active.items.map(itemRow));
  renderPreflight(s.preflight);

  // Bluetooth scan list: helps when the clicker is not found (wrong name, out of range, taken by another device)
  $('ble-card').hidden = !s.ble.enabled;
  $('ble-state').textContent = `State: ${s.ble.state}` + (s.ble.error ? ` — ${s.ble.error}` : '')
    + (s.ble.seen.length ? '' : ' — no scan finished yet');
  $('ble-seen').replaceChildren(
    h('tr', {}, ...['Name', 'Address', 'Signal', ''].map((t) => h('th', {}, t))),
    ...s.ble.seen.map((d) => h('tr', {}, h('td', {}, d.name || '(no name)'), h('td', {}, d.address),
      h('td', {}, d.rssi + ' dBm'), h('td', {}, d.match ? '← the clicker' : ''))));

  // per-mode panels
  document.querySelectorAll('.mode-panel').forEach((p) => p.classList.toggle('show', p.dataset.mode === s.mode));
  if (s.mode === 'agenda') renderAgenda(s.data.agenda);
  if (s.mode === 'tally') renderTally(s.data.tally);
  if (s.mode === 'raise') renderRaise(s.data.raise, s.data.tally);
  if (s.mode === 'checklist') renderChecklist(s.data.checklist);
  if (s.mode === 'notepad') renderNotepad(s.data.notepad);
}

function renderPreflight(p) {
  if (!p) { $('preflight-info').textContent = 'Not run yet.'; $('preflight-out').replaceChildren(); return; }
  $('preflight-info').textContent = (p.ok ? 'READY' : 'NOT READY') + ' — ' + new Date(p.at * 1000).toLocaleTimeString();
  const out = [];
  for (const m of Object.values(p.modes)) out.push(h('h2', {}, m.title), ...m.items.map(itemRow));
  if (p.probes.length) out.push(h('h2', {}, 'Active probes'), ...p.probes.map((x) =>
    h('div', { class: 'item' }, h('div', { class: 'dot ' + x.state }), h('div', {}, h('div', {}, x.label), h('div', { class: 'detail' }, x.detail)))));
  $('preflight-out').replaceChildren(...out);
}

$('preflight-btn').onclick = async () => {
  $('preflight-info').textContent = 'Running…';
  await api('/api/preflight?mode=all', 'POST');
};

function renderAgenda(d) {
  $('agenda').replaceChildren(
    h('div', { class: 'big' }, `${d.card + 1}/${d.cards}  ${d.title}`),
    h('div', {}, `Tally ${d.tally}  ·  timer ${d.timer_running ? 'running' : 'stopped'}`),
    h('div', { class: 'row' },
      h('button', { onclick: () => api('/gesture?mask=4&kind=2', 'POST') }, 'Previous'),
      h('button', { onclick: () => api('/gesture?mask=4&kind=1', 'POST') }, 'Next'),
      h('button', { onclick: () => api('/gesture?mask=1&kind=1', 'POST') }, 'Tally +1'),
      h('button', { onclick: () => api('/gesture?mask=2&kind=1', 'POST') }, 'Timer')));
}

function nameOf(d, r) { return (d.names && d.names[r.mac]) || r.label; }

function renderTally(d) {
  const latest = Object.entries(d.latest);
  const max = Math.max(1, ...latest.map(([, n]) => n));
  $('tally').replaceChildren(
    h('div', {}, `Receiver: ${d.receiver_mac || 'none'}${d.channel ? ' ch ' + d.channel : ''}`
      + (d.receiver_age != null ? `, heartbeat ${d.receiver_age}s ago` : '')),
    h('div', {}, `Presses ${d.total}  ·  answered ${d.answered}/${d.remotes.length} remotes  ·  duplicates dropped ${d.duplicates}  ·  missed ${d.missed}`),
    h('h2', {}, 'Current answer per remote'),
    ...latest.map(([a, n]) => h('div', { class: 'row' }, h('b', { style: 'width:80px' }, a),
      h('div', { class: 'bar', style: `width:${(n / max) * 60}%` }), String(n))),
    h('h2', {}, 'Remotes'),
    h('table', {}, h('tr', {}, ...['Remote', 'MAC', 'Answer', 'Presses', 'Missed', 'RSSI', 'Seen'].map((t) => h('th', {}, t))),
      ...d.remotes.map((r) => h('tr', {}, h('td', {}, nameOf(d, r)), h('td', {}, r.mac), h('td', {}, r.last_answer),
        h('td', {}, r.presses), h('td', {}, r.missed), h('td', {}, r.rssi + ' dBm'),
        h('td', {}, r.age == null ? '-' : r.age + 's ago')))));
}
$('tally-reset').onclick = () => api('/api/tally/reset', 'POST');

function renderRaise(d, t) {
  $('raise').replaceChildren(
    h('div', {}, d.first_only ? 'First click only (buzzer): the first press wins.' : 'Queue: everyone who pressed, in order.'),
    ...(d.queue.length ? d.queue.map((e, i) => h('div', { class: i === 0 ? 'big' : 'row' },
      `${i + 1}. ${e.name}`, i ? h('span', { class: 'label' }, `  +${e.delta.toFixed(2)} s`) : ''))
      : [h('div', { class: 'label' }, 'Waiting for a hand ...')]),
    d.first_only ? h('div', { class: 'label' }, `Too late: ${d.late}`) : '');
  $('raise-first').textContent = d.first_only ? 'Switch to queue' : 'Switch to first-only';
  // name inputs: rebuilt only when the set of remotes changes, so typing is never interrupted
  const key = t.remotes.map((r) => r.mac).join(',');
  if ($('names').dataset.key !== key) {
    $('names').dataset.key = key;
    $('names').replaceChildren(...t.remotes.map((r) => h('div', { class: 'row' },
      h('code', {}, `${r.label}  ${r.mac}`),
      h('input', { value: (t.names && t.names[r.mac]) || '', placeholder: r.label, maxlength: '20',
        onchange: (e) => api('/api/remotes/' + encodeURIComponent(r.mac), 'PUT', { name: e.target.value }) }))));
  }
}
$('raise-next').onclick = () => api('/api/raise/next', 'POST');
$('raise-clear').onclick = () => api('/api/raise/clear', 'POST');
$('raise-first').onclick = () => api('/api/raise/first-only', 'POST');

function renderChecklist(d) {
  $('tasks').replaceChildren(...d.tasks.map((t, i) => h('li',
    { class: (t.done ? 'done ' : '') + (i === d.index ? 'current' : '') },
    h('input', { type: 'checkbox', ...(t.done ? { checked: '' } : {}), onchange: (e) => api('/api/checklist/' + t.id, 'PATCH', { done: e.target.checked }) }),
    h('span', { onclick: () => api(`/api/checklist/${t.id}/select`, 'POST') }, t.text),
    h('button', { onclick: () => api('/api/checklist/' + t.id, 'DELETE') }, 'Delete'))));
}
$('task-form').onsubmit = async (e) => {
  e.preventDefault();
  const text = $('task-input').value.trim();
  if (!text) return;
  $('task-input').value = '';
  await api('/api/checklist', 'POST', { text });
};

let noteTimer = null;
function renderNotepad(d) {
  const box = $('note');
  if (document.activeElement !== box && box.value !== d.text) box.value = d.text;  // never fight the typist
  $('note-count').textContent = box.value.length;
}
$('note').addEventListener('input', () => {
  $('note-count').textContent = $('note').value.length;
  clearTimeout(noteTimer);
  noteTimer = setTimeout(() => api('/api/notepad', 'PUT', { text: $('note').value }), 150);
});

connect();
