"""HTTP + WebSocket server.

  WS   /              glasses app (upgrade on the root path, the same contract as gatt-combo-demo)
  WS   /ws/web        control web page: full state pushed on every change
  GET  /              the web page (when not a WebSocket upgrade)
  REST /api/...       state, mode, health/preflight, checklist, notepad, tally, raise, say
  POST /gesture /input   simulate the clicker / the glasses (testing)
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from aiohttp import WSMsgType, web

from . import health
from .core import Core
from .modes.checklist import ChecklistMode
from .modes.notepad import NotepadMode
from .modes.raise_hand import RaiseHandMode

log = logging.getLogger("hub.server")
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def _json(data, status: int = 200) -> web.Response:
    return web.json_response(data, status=status)


async def _body(request: web.Request) -> dict:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except (ValueError, json.JSONDecodeError):
        return {}


def make_app(core: Core) -> web.Application:
    checklist: ChecklistMode = core.modes["checklist"]  # type: ignore[assignment]
    notepad: NotepadMode = core.modes["notepad"]  # type: ignore[assignment]
    raise_hand: RaiseHandMode = core.modes["raise"]  # type: ignore[assignment]

    # ---- glasses WebSocket ---------------------------------------------------------
    async def glasses_ws(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=15)
        await ws.prepare(request)
        core.glasses.add(ws)
        log.info("glasses client connected (%d)", len(core.glasses))
        await core.send_screen_to(ws)
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            try:
                data = json.loads(msg.data)
            except ValueError:
                continue
            kind = data.get("type")
            if kind == "input" and data.get("key") in ("tap", "up", "down"):
                await core.on_key(data["key"])
            elif kind == "ack" and isinstance(data.get("seq"), int):
                core.on_ack(data["seq"])
            elif kind == "hello":
                log.info("hello from %s", data.get("app"))
                await core.show_notice()  # what the active mode needs, right when the glasses connect
        core.glasses.discard(ws)
        log.info("glasses client left (%d)", len(core.glasses))
        return ws

    async def web_ws(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=15)
        await ws.prepare(request)
        core.web.add(ws)
        await ws.send_str(json.dumps(core.snapshot()))
        async for _ in ws:
            pass
        core.web.discard(ws)
        return ws

    async def root(request: web.Request) -> web.StreamResponse:
        if request.headers.get("Upgrade", "").lower() == "websocket":
            return await glasses_ws(request)
        return web.FileResponse(WEB_DIR / "index.html")

    # ---- REST ---------------------------------------------------------------------------
    async def state(_r: web.Request) -> web.Response:
        return _json(core.snapshot())

    async def set_mode(r: web.Request) -> web.Response:
        mode = (await _body(r)).get("mode") or r.query.get("mode", "")
        if not await core.set_mode(mode):
            return _json({"error": f"unknown mode {mode!r}"}, 400)
        return _json({"ok": True, "mode": core.active_id})

    async def menu(r: web.Request) -> web.Response:
        await core.open_menu(r.query.get("open", "1") != "0")
        return _json({"ok": True})

    async def api_health(_r: web.Request) -> web.Response:
        return _json({"modes": {m.id: health.mode_items(core, m) for m in core.modes.values()},
                      "alerts": core.alerts, "preflight": core.last_preflight})

    async def api_preflight(r: web.Request) -> web.Response:
        scope = r.query.get("mode", "all")
        result = await health.preflight(core, None if scope == "all" else [scope])
        await core.push(force=True)
        return _json(result)

    async def say(r: web.Request) -> web.Response:
        core.override = (await r.text()).strip() or None
        await core.push(force=True)
        return _json({"ok": True})

    async def gesture(r: web.Request) -> web.Response:
        """Simulate the clicker: POST /gesture?mask=6&kind=1  (mask is decimal, 6 = red+white)."""
        await core.on_gesture(int(r.query.get("mask", 1)), int(r.query.get("kind", 1)))
        return _json({"ok": True, "last_input": core.last_input})

    async def key(r: web.Request) -> web.Response:
        k = r.query.get("key", "")
        if k not in ("tap", "up", "down"):
            return _json({"error": "key must be tap, up or down"}, 400)
        await core.on_key(k)
        return _json({"ok": True, "last_input": core.last_input})

    # checklist
    async def cl_list(_r: web.Request) -> web.Response:
        return _json(checklist.snapshot())

    async def cl_add(r: web.Request) -> web.Response:
        task = checklist.add(str((await _body(r)).get("text", "")))
        if task is None:
            return _json({"error": "empty task"}, 400)
        await core.push()
        return _json(task, 201)

    async def cl_patch(r: web.Request) -> web.Response:
        body = await _body(r)
        tid = int(r.match_info["id"])
        if not checklist.set_done(tid, body.get("done")):
            return _json({"error": "no such task"}, 404)
        await core.push()
        return _json({"ok": True})

    async def cl_delete(r: web.Request) -> web.Response:
        if not checklist.remove(int(r.match_info["id"])):
            return _json({"error": "no such task"}, 404)
        await core.push()
        return _json({"ok": True})

    async def cl_select(r: web.Request) -> web.Response:
        tid = int(r.match_info["id"])
        for i, t in enumerate(checklist.tasks):
            if t["id"] == tid:
                checklist.index = i
                checklist._save()
                await core.push()
                return _json({"ok": True})
        return _json({"error": "no such task"}, 404)

    # notepad
    async def np_get(_r: web.Request) -> web.Response:
        return _json(notepad.snapshot())

    async def np_put(r: web.Request) -> web.Response:
        notepad.set_text(str((await _body(r)).get("text", "")))
        await core.push()
        return _json({"ok": True})

    # tally, hand raise, remote names
    async def tally_reset(_r: web.Request) -> web.Response:
        core.tally.reset()
        await core.push()
        return _json({"ok": True})

    async def raise_action(r: web.Request) -> web.Response:
        action = r.match_info["action"]
        fn = {"next": raise_hand.next, "clear": raise_hand.clear, "first-only": raise_hand.toggle_first_only}.get(action)
        if fn is None:
            return _json({"error": "action must be next, clear or first-only"}, 404)
        fn()
        await core.push()
        return _json({"ok": True})

    async def remote_rename(r: web.Request) -> web.Response:
        core.set_remote_name(r.match_info["mac"], str((await _body(r)).get("name", "")))
        await core.push()
        return _json({"ok": True})

    app = web.Application()
    app.router.add_get("/", root)
    app.router.add_get("/ws/web", web_ws)
    app.router.add_static("/static/", WEB_DIR, show_index=False)
    app.router.add_get("/api/state", state)
    app.router.add_post("/api/mode", set_mode)
    app.router.add_post("/api/menu", menu)
    app.router.add_get("/api/health", api_health)
    app.router.add_post("/api/preflight", api_preflight)
    app.router.add_post("/say", say)
    app.router.add_post("/gesture", gesture)
    app.router.add_post("/input", key)
    app.router.add_get("/api/checklist", cl_list)
    app.router.add_post("/api/checklist", cl_add)
    app.router.add_patch("/api/checklist/{id}", cl_patch)
    app.router.add_delete("/api/checklist/{id}", cl_delete)
    app.router.add_post("/api/checklist/{id}/select", cl_select)
    app.router.add_get("/api/notepad", np_get)
    app.router.add_put("/api/notepad", np_put)
    app.router.add_post("/api/tally/reset", tally_reset)
    app.router.add_post("/api/raise/{action}", raise_action)
    app.router.add_put("/api/remotes/{mac}", remote_rename)
    return app
