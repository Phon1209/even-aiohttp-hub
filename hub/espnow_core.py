"""ESP-NOW receiver protocol and shared tally, refactored from espnow-demo/hub/espnow_hub.py.

No printing and no IO here: parse_line() turns a serial line into an event dict, and
Tally.apply() updates the counts and returns a log message (or None).

Serial lines from the receiver (espnow-demo/PROTOCOL.md):
    R <receiver mac> <channel>                                          heartbeat, every 5 s
    D <remote mac>                                                      a remote is pairing
    H <remote mac> delivered|failed                                     receiver's HERE reply
    P <mac> <boot> <counter> <mask> <kind> <held ms> <rssi>             one press
    E <message>                                                         error
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterator

BUTTON_NAMES = {0: "A", 1: "B", 2: "C"}  # bit -> name, must match the remote firmware


def mask_name(mask: int) -> str:
    return "+".join(BUTTON_NAMES.get(b, f"bit{b}") for b in range(16) if mask >> b & 1) or "none"


def parse_line(line: str) -> dict[str, Any] | None:
    """One serial line -> event dict, or None if it is not a valid line."""
    parts = line.split()
    if not parts:
        return None
    try:
        kind = parts[0]
        if kind == "R" and len(parts) >= 3:
            return {"type": "ready", "mac": parts[1], "channel": parts[2]}
        if kind == "D" and len(parts) >= 2:
            return {"type": "pairing", "mac": parts[1]}
        if kind == "H" and len(parts) >= 3:
            return {"type": "reply", "mac": parts[1], "status": parts[2]}
        if kind == "P" and len(parts) >= 8:
            boot, counter, mask, pkind, held, rssi = (int(x) for x in parts[2:8])
            return {"type": "press", "mac": parts[1], "boot": boot, "counter": counter,
                    "mask": mask, "kind": pkind, "held": held, "rssi": rssi}
        if kind == "E":
            return {"type": "error", "text": line}
    except ValueError:
        return None
    return None


@dataclass
class Remote:
    label: str              # short name shown on screen, e.g. "R3"
    mac: str = ""
    boot: int = -1
    last_counter: int = -1
    presses: int = 0
    missed: int = 0         # gaps in the counter: presses that never arrived
    last_answer: str = "-"
    rssi: int = 0
    last_seen: float = 0.0  # monotonic time of the last line from this remote


@dataclass
class Tally:
    remotes: dict[str, Remote] = field(default_factory=dict)
    total: int = 0          # ONE shared counter: every new press from any remote
    duplicates: int = 0     # copies dropped (a retry that was delivered twice)
    per_answer: Counter = field(default_factory=Counter)
    receiver_mac: str = ""
    channel: str = ""
    last_ready: float = 0.0   # monotonic time of the last receiver heartbeat
    last_error: str = ""
    last_result: str | None = None  # result of the latest press: the answer, or 'dup'

    def remote(self, mac: str) -> Remote:
        if mac not in self.remotes:
            self.remotes[mac] = Remote(label=f"R{len(self.remotes) + 1}", mac=mac)
        return self.remotes[mac]

    def press(self, mac: str, boot: int, counter: int, mask: int, kind: int, held: int, rssi: int,
              now: float = 0.0) -> tuple[str, bool]:
        """Returns (answer or 'dup', restarted?)."""
        r = self.remote(mac)
        r.rssi = rssi
        r.last_seen = now
        restarted = False
        if boot != r.boot:  # first press from this remote, or it restarted
            restarted = r.boot != -1
            r.boot, r.last_counter = boot, counter - 1
        if counter == r.last_counter:
            self.duplicates += 1
            return "dup", restarted
        gap = (counter - r.last_counter - 1) % 65536  # handles the 16-bit wrap-around
        if 0 < gap < 1000:
            r.missed += gap
        r.last_counter = counter
        r.presses += 1
        self.total += 1
        answer = mask_name(mask) + (" long" if kind == 2 else "")
        r.last_answer = answer
        self.per_answer[answer] += 1
        return answer, restarted

    def apply(self, ev: dict[str, Any], now: float) -> str | None:
        """Update from a parsed event. Returns a log message, or None for nothing worth logging."""
        t = ev["type"]
        self.last_result = None
        if t == "ready":
            first = self.last_ready == 0.0
            self.receiver_mac, self.channel, self.last_ready = ev["mac"], ev["channel"], now
            return f"receiver ready: {ev['mac']} on channel {ev['channel']}" if first else None
        if t == "pairing":
            r = self.remote(ev["mac"])
            r.last_seen = now
            return f"remote {r.label} ({ev['mac']}) is pairing"
        if t == "reply":
            return f"reply to {self.remote(ev['mac']).label}: {ev['status']}"
        if t == "error":
            self.last_error = ev["text"]
            return f"receiver error: {ev['text']}"
        if t == "press":
            result, restarted = self.press(ev["mac"], ev["boot"], ev["counter"], ev["mask"], ev["kind"],
                                           ev["held"], ev["rssi"], now)
            self.last_result = result
            label = self.remote(ev["mac"]).label
            note = f" ({label} restarted)" if restarted else ""
            if result == "dup":
                return f"{label} #{ev['counter']}: duplicate, dropped{note}"
            return f"{label} #{ev['counter']}: {result} ({ev['held']} ms, {ev['rssi']} dBm){note}"
        return None

    def reset(self) -> None:
        """Zero the counts but keep remotes and their counters, so dedup keeps working."""
        self.total = self.duplicates = 0
        self.per_answer.clear()
        for r in self.remotes.values():
            r.presses = r.missed = 0
            r.last_answer = "-"

    def latest(self) -> Counter:
        """Each remote's most recent answer, counted (the poll result)."""
        return Counter(r.last_answer for r in self.remotes.values() if r.presses)

    def snapshot(self, now: float) -> dict[str, Any]:
        return {
            "total": self.total,
            "duplicates": self.duplicates,
            "missed": sum(r.missed for r in self.remotes.values()),
            "answered": sum(1 for r in self.remotes.values() if r.presses),
            "latest": dict(self.latest().most_common()),
            "per_answer": dict(self.per_answer.most_common()),
            "receiver_mac": self.receiver_mac,
            "channel": self.channel,
            "receiver_age": round(now - self.last_ready, 1) if self.last_ready else None,
            "remotes": [
                {"label": r.label, "mac": r.mac, "presses": r.presses, "missed": r.missed,
                 "last_answer": r.last_answer, "rssi": r.rssi,
                 "age": round(now - r.last_seen, 1) if r.last_seen else None}
                for r in self.remotes.values()
            ],
        }


def fake_lines() -> Iterator[str]:
    """Made-up input for --sim and tests: 3 remotes, a duplicate, a gap and a restart."""
    macs = ["aa:00:00:00:00:01", "aa:00:00:00:00:02", "aa:00:00:00:00:03"]
    yield "R 40:4c:ca:00:00:00 1"
    for m in macs:
        yield f"D {m}"
    counters = {m: 0 for m in macs}
    for i in range(12):
        m = random.choice(macs)
        counters[m] += 1
        line = f"P {m} 7 {counters[m]} {random.choice([1, 2, 4, 6])} {random.choice([1, 1, 2])} 120 -55"
        yield line
        if i == 3:
            yield line  # a delivered retry: must be dropped
        if i == 6:
            counters[m] += 1  # skip a counter: shows up as "missed"
    yield f"P {macs[0]} 9 1 1 1 90 -60"  # remote 1 restarted (new boot id)
