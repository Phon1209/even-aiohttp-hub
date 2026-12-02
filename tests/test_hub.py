import asyncio
import time

import pytest

from hub import health
from hub.core import Core
from hub.espnow_core import Tally, fake_lines, parse_line


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def core(tmp_path):
    return Core(tmp_path, sim=True, ble_enabled=False, serial_enabled=False)


# ---- ESP-NOW protocol -----------------------------------------------------------------
def test_parse_line():
    assert parse_line("R 40:4c:ca:00:00:00 1") == {"type": "ready", "mac": "40:4c:ca:00:00:00", "channel": "1"}
    assert parse_line("P aa 7 3 6 2 120 -55")["mask"] == 6
    assert parse_line("P aa 7 x 6 2 120 -55") is None  # bad number
    assert parse_line("") is None and parse_line("???") is None


def test_dedup_gap_restart_and_wrap():
    t = Tally()
    assert t.press("m", 7, 1, 1, 1, 100, -50)[0] == "A"
    assert t.press("m", 7, 1, 1, 1, 100, -50)[0] == "dup"      # a delivered retry
    t.press("m", 7, 3, 2, 1, 100, -50)                          # counter 2 never arrived
    assert t.remotes["m"].missed == 1 and t.total == 2 and t.duplicates == 1
    _, restarted = t.press("m", 9, 1, 4, 1, 100, -50)           # new boot id
    assert restarted
    t.press("m", 9, 65535, 1, 1, 100, -50)
    t.press("m", 9, 0, 1, 1, 100, -50)                          # 16-bit wrap is not a gap
    assert t.remotes["m"].missed == 1  # the wrap (65535 -> 0) and the huge jump are not counted as misses


def test_fake_lines_flow_and_reset():
    t = Tally()
    for line in fake_lines():
        ev = parse_line(line)
        assert ev is not None
        t.apply(ev, 1.0)
    assert len(t.remotes) == 3 and t.duplicates == 1 and t.total > 0
    t.reset()
    assert t.total == 0 and all(r.presses == 0 for r in t.remotes.values())
    assert t.press("aa:00:00:00:00:01", 9, 1, 1, 1, 1, 1)[0] == "dup"  # counters kept: dedup still works


# ---- modes, menu, input routing ---------------------------------------------------------
def test_agenda_gestures(core):
    async def go():
        a = core.modes["agenda"]
        await core.on_gesture(4, 1)  # white: next
        assert a.card == 1
        await core.on_gesture(1, 1)  # yellow: tally
        assert a.tally == 1
        await core.on_gesture(5, 1)  # yellow+white: unmapped
        assert core.last_input.endswith("(unused)")
        await core.on_key("down")
        assert a.card == 2
    run(go())


def test_menu_navigation_and_mode_switch(core):
    async def go():
        await core.on_gesture(6, 2)  # red+white long opens the menu
        assert core.menu_open and "Select mode" in core.screen()[0]
        await core.on_gesture(4, 1)  # white: down
        await core.on_gesture(2, 1)  # red: select
        assert not core.menu_open and core.active_id == "espnow"
        assert core.notice is not None
        assert core.store.get("last_mode") == "espnow"
        await core.on_gesture(6, 2)
        await core.on_key("down")
        await core.on_key("tap")
        assert core.active_id == "checklist"
    run(go())


def test_checklist_ops_and_persistence(core, tmp_path):
    cl = core.modes["checklist"]
    assert cl.add("   ") is None
    a, b = cl.add("first"), cl.add("second")
    cl.add("second")  # duplicate text must not confuse deletes
    assert cl.remove(b["id"]) and [t["text"] for t in cl.tasks] == ["first", "second"]
    assert cl.set_done(a["id"]) and cl.tasks[0]["done"]
    run(core.set_mode("checklist"))
    run(core.on_gesture(4, 1))  # white: next
    assert cl.index == 1 and "[ ] second" in core.screen()[0]
    again = Core(tmp_path, sim=True, ble_enabled=False, serial_enabled=False)  # reload from disk
    assert [t["text"] for t in again.modes["checklist"].tasks] == ["first", "second"]


def test_notepad_scroll(core):
    np = core.modes["notepad"]
    assert "empty" in np.render()
    np.set_text("\n".join(f"line {i}" for i in range(20)))
    run(core.set_mode("notepad"))
    run(core.on_key("down"))
    assert np.offset == 3 and np.render().startswith("line 3")


def test_screen_limits(core):
    text, corner = core.screen()
    assert len(text) <= 400 and len(corner) <= 80


# ---- health ---------------------------------------------------------------------------------
def test_alert_when_clicker_is_lost_and_clears(tmp_path):
    c = Core(tmp_path, sim=False, ble_enabled=True, serial_enabled=False)
    c.set_ble("connected AA:BB")
    health.update_alerts(c)
    assert c.alerts == {}
    c.set_ble("disconnected")
    assert health.update_alerts(c) and "clicker lost" in c.alerts["clicker"]
    assert "! clicker lost" in c.screen()[1]
    c.set_ble("connected AA:BB")
    health.update_alerts(c)
    assert c.alerts == {}


def test_espnow_receiver_heartbeat_goes_stale(tmp_path):
    c = Core(tmp_path, ble_enabled=False, serial_enabled=True)
    c.set_serial("open", "COM9")
    assert health.CHECKS["espnow_receiver"](c, time.monotonic()).state == "fail"  # no heartbeat yet
    async def beat():  # handle_espnow_line runs on the event loop in production
        c.handle_espnow_line("R aa:bb 1")
    run(beat())
    assert health.CHECKS["espnow_receiver"](c, time.monotonic()).state == "ok"
    assert health.CHECKS["espnow_receiver"](c, time.monotonic() + 30).state == "fail"  # went quiet


def test_display_confirmation(tmp_path):
    class FakeWs:
        async def send_str(self, _):
            pass

    c = Core(tmp_path, ble_enabled=False, serial_enabled=False)
    now = time.monotonic()
    assert health.check_display(c, now).state == "na"          # no glasses
    c.glasses.add(FakeWs())
    run(c.push(force=True))
    assert health.check_display(c, now + 10).state == "fail"   # sent, never confirmed
    c.on_ack(c.sent_seq)
    assert health.check_display(c, time.monotonic()).state == "ok"


def test_preflight_runs_without_hardware(core):
    result = run(health.preflight(core))
    assert set(result["modes"]) == {"agenda", "espnow", "checklist", "notepad"}
    assert "Result:" in health.format_preflight(result)
