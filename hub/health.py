"""Equipment requirements, connectivity checks, preflight and the live watcher.

Every mode lists the equipment it needs (Requirement). Each equipment item has a passive
check that only reads live state (cheap, run every second), and preflight adds a few
active probes (a test text on the glasses, a clicker LED blink).

States: ok | warn | fail | na.   na = switched off on purpose (--no-ble, --serial none),
so it never raises an alert and never fails a preflight.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from .util import bluetooth_hint, serial_permission_hint

if TYPE_CHECKING:
    from .core import Core

RECEIVER_STALE_S = 7.0   # the receiver sends a heartbeat every 5 s
DISPLAY_STALE_S = 5.0    # a text sent to the glasses should be confirmed within this


@dataclass
class Check:
    state: str
    detail: str = ""


@dataclass(frozen=True)
class Item:
    id: str
    label: str   # shown on the web page
    short: str   # shown on the glasses (a few characters)
    hint: str    # what to do when it is not ready


@dataclass(frozen=True)
class Requirement:
    id: str
    optional: bool = False


ITEMS: dict[str, Item] = {i.id: i for i in [
    Item("glasses", "G2 glasses app connected (phone with the Even app, or the simulator)", "glasses",
         "Scan the QR code from run.py with the Even Hub scanner on the phone, or start the simulator "
         "(run.py --simulator)."),
    Item("display", "Glasses display confirming updates", "display",
         "The app is connected but not confirming texts. Close and reopen it on the phone."),
    Item("ble_adapter", "Bluetooth adapter available", "bluetooth", bluetooth_hint()),
    Item("clicker", "G2-Combo clicker (ESP32-S3, 3 buttons) connected over BLE", "clicker",
         "Power the clicker (USB or battery) and keep it close. Only one computer can hold it at a time."),
    Item("clicker_input", "Clicker buttons sending gestures", "buttons", "Press any clicker button."),
    Item("espnow_receiver", "ESP-NOW receiver (ESP32-C3) on USB, sending heartbeats", "receiver",
         "Plug in the receiver. " + serial_permission_hint()),
    Item("espnow_remotes", "ESP-NOW remotes (ESP32-C3) powered and paired", "remotes",
         "Power the remotes and press a button on each so they pair."),
    Item("web", "Control web page open", "web", "Open the hub address in a browser on this or another device."),
    Item("network", "Network address for the phone", "network",
         "Connect to Wi-Fi (or a phone hotspot), or use Tailscale."),
    Item("persistence", "Data folder writable (checklist/notepad are saved)", "storage",
         "Check the permissions of the hub data folder (--data-dir)."),
]}


# ---- passive checks ---------------------------------------------------------------------------
def _ago(t: float | None, now: float) -> str:
    return "never" if not t else f"{now - t:.0f}s ago"


def check_glasses(core: "Core", now: float) -> Check:
    n = len(core.glasses)
    if n:
        return Check("ok", f"{n} connected")
    return Check("warn" if core.sim else "fail", "no glasses app connected")


def check_display(core: "Core", now: float) -> Check:
    if not core.glasses:
        return Check("na", "waiting for the glasses app")
    if core.sent_seq > core.acked_seq and now - core.sent_at > DISPLAY_STALE_S:
        return Check("fail", f"no confirmation for {now - core.sent_at:.0f}s")
    if core.acked_at:
        return Check("ok", f"confirmed {_ago(core.acked_at, now)}")
    return Check("warn", "no confirmation received yet")


def check_ble_adapter(core: "Core", now: float) -> Check:
    if not core.ble_enabled:
        return Check("na", "BLE is off (--no-ble / --sim)")
    if core.ble_state in ("error", "unavailable"):
        return Check("fail", core.ble_error or core.ble_state)
    return Check("ok", "adapter responding")


def check_clicker(core: "Core", now: float) -> Check:
    if not core.ble_enabled:
        return Check("na", "BLE is off (--no-ble / --sim)")
    if core.ble_state.startswith("connected"):
        return Check("ok", core.ble_state)
    if core.ble_state in ("error", "unavailable"):
        return Check("fail", core.ble_error or core.ble_state)
    return Check("warn", core.ble_state)  # scanning / disconnected


def check_clicker_input(core: "Core", now: float) -> Check:
    if not core.ble_enabled:
        return Check("na", "BLE is off (--no-ble / --sim)")
    if core.last_gesture_at is None:
        return Check("warn", "no gesture received yet")
    return Check("ok", f"last gesture {_ago(core.last_gesture_at, now)}")


def check_espnow_receiver(core: "Core", now: float) -> Check:
    if not core.serial_enabled:
        return Check("na", "ESP-NOW is off (--serial none)")
    if core.serial_state in ("error", "searching"):
        return Check("fail" if core.serial_state == "error" else "warn", core.serial_error or "looking for the receiver")
    age = now - core.tally.last_ready if core.tally.last_ready else None
    if age is not None and age <= RECEIVER_STALE_S:
        return Check("ok", f"{core.serial_port or 'receiver'}, heartbeat {age:.0f}s ago")
    if core.serial_state in ("open", "probing"):
        return Check("fail", f"{core.serial_port}: open, but no heartbeat from the receiver")
    return Check("fail", core.serial_error or core.serial_state)


def check_espnow_remotes(core: "Core", now: float) -> Check:
    if not core.serial_enabled:
        return Check("na", "ESP-NOW is off (--serial none)")
    remotes = core.tally.remotes
    expected = core.store.get("expected_remotes", []) or []
    missing = [m for m in expected if m not in remotes]
    if missing:
        return Check("warn", f"not seen yet: {', '.join(missing)}")
    if not remotes:
        return Check("warn", "no remote seen yet")
    newest = max(r.last_seen for r in remotes.values())
    return Check("ok", f"{len(remotes)} seen, latest {_ago(newest, now)}")


def check_web(core: "Core", now: float) -> Check:
    n = len(core.web)
    return Check("ok", f"{n} open") if n else Check("warn", "no web page open")


def check_network(core: "Core", now: float) -> Check:
    if core.urls:
        return Check("ok", ", ".join(core.urls))
    return Check("warn", "no LAN address found (localhost only)")


def check_persistence(core: "Core", now: float) -> Check:
    if core.store.writable():
        return Check("ok", str(core.store.dir))
    return Check("fail", core.store.error or "not writable")


CHECKS: dict[str, Callable[["Core", float], Check]] = {
    "glasses": check_glasses, "display": check_display, "ble_adapter": check_ble_adapter,
    "clicker": check_clicker, "clicker_input": check_clicker_input,
    "espnow_receiver": check_espnow_receiver, "espnow_remotes": check_espnow_remotes,
    "web": check_web, "network": check_network, "persistence": check_persistence,
}


def item_status(core: "Core", req: Requirement, now: float | None = None) -> dict:
    now = time.monotonic() if now is None else now
    item = ITEMS[req.id]
    c = CHECKS[req.id](core, now)
    return {"id": item.id, "label": item.label, "short": item.short, "optional": req.optional,
            "state": c.state, "detail": c.detail, "hint": item.hint}


def mode_items(core: "Core", mode) -> list[dict]:
    now = time.monotonic()
    return [item_status(core, r, now) for r in mode.requires]


def mode_summary(items: list[dict]) -> str:
    """Worst state among the required (non-optional) items: ok | warn | fail."""
    states = [i["state"] for i in items if not i["optional"]]
    return "fail" if "fail" in states else "warn" if "warn" in states else "ok"


MARK = {"ok": "ok", "warn": "?", "fail": "!", "na": "-"}


def notice_text(mode, items: list[dict]) -> str:
    """The launch notice for the glasses: at most 6 short lines."""
    lines = [f"{mode.title} needs:"]
    for i in items[:5]:
        opt = " (opt)" if i["optional"] else ""
        lines.append(f"[{MARK[i['state']]}] {i['short']}{opt}")
    return "\n".join(lines)


# ---- live watcher -----------------------------------------------------------------------------
def update_alerts(core: "Core") -> bool:
    """Compare the active mode's equipment with what was ready before. Returns True if alerts changed."""
    items = mode_items(core, core.mode)
    alerts: dict[str, str] = {}
    for i in items:
        if i["state"] == "ok":
            core.seen_ok.add(i["id"])
        elif i["state"] in ("warn", "fail") and i["id"] in core.seen_ok:
            alerts[i["id"]] = f"{i['short']} lost"
    changed = alerts != core.alerts
    for key in alerts.keys() - core.alerts.keys():
        core.log.warning("ALERT: %s (%s)", alerts[key], next(i["detail"] for i in items if i["id"] == key))
    for key in core.alerts.keys() - alerts.keys():
        core.log.info("recovered: %s", key)
    core.alerts = alerts
    return changed


# ---- preflight --------------------------------------------------------------------------------
async def preflight(core: "Core", mode_ids: list[str] | None = None) -> dict:
    """Passive checks for the chosen modes plus active probes. Never raises."""
    probes: list[dict] = []

    if core.glasses:
        ok = await core.probe_display()
        probes.append({"id": "display_probe", "label": "Test text shown on the glasses",
                       "state": "ok" if ok else "fail",
                       "detail": "confirmed by the glasses app" if ok else "no confirmation within 3 s"})
    if core.led_writer:
        try:
            await core.led_writer(2)
            probes.append({"id": "led_probe", "label": "Clicker LED blink (write path)", "state": "ok",
                           "detail": "blink sent, check that the clicker LED blinks magenta"})
        except Exception as e:  # noqa: BLE001
            probes.append({"id": "led_probe", "label": "Clicker LED blink (write path)", "state": "fail",
                           "detail": str(e)})

    modes = [core.modes[m] for m in (mode_ids or list(core.modes)) if m in core.modes]
    result = {
        "at": time.time(),
        "modes": {m.id: {"title": m.title, "items": mode_items(core, m)} for m in modes},
        "probes": probes,
    }
    states = [i["state"] for m in result["modes"].values() for i in m["items"] if not i["optional"]]
    states += [p["state"] for p in probes]
    result["ok"] = "fail" not in states
    core.last_preflight = result
    return result


def format_preflight(result: dict) -> str:
    icon = {"ok": "PASS", "warn": "WARN", "fail": "FAIL", "na": " -- "}
    out: list[str] = []
    for m in result["modes"].values():
        out.append(f"\n== {m['title']}")
        for i in m["items"]:
            opt = " (optional)" if i["optional"] else ""
            out.append(f"  [{icon[i['state']]}] {i['label']}{opt}: {i['detail']}")
            if i["state"] in ("warn", "fail"):
                out.append(f"         -> {i['hint']}")
    if result["probes"]:
        out.append("\n== Active probes")
        for p in result["probes"]:
            out.append(f"  [{icon[p['state']]}] {p['label']}: {p['detail']}")
    out.append("\nResult: " + ("READY" if result["ok"] else "NOT READY (see FAIL lines)"))
    return "\n".join(out)


async def watcher(core: "Core") -> None:
    """Re-check every 2 s; alert as soon as something that worked stops working."""
    while True:
        await asyncio.sleep(2)
        try:
            if update_alerts(core):
                await core.push(force=True)
        except Exception:  # noqa: BLE001 - the watcher must never die
            core.log.exception("watcher error")
