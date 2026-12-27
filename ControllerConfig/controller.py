#!/usr/bin/env python3
# Discadia Controller Config CD
# Interactive gamepad mapper. Reads/Writes /etc/discadia/controller.json.
# No external dependencies.

import os
import sys
import json
import glob
import struct
import select
import curses

CONFIG_PATH = "/etc/discadia/controller.json"

# Order of mapping. Directional first (no skip). Then the rest (DOWN = skip).
MAPPING_ORDER = [
    ("dpad_up",      "Press [UP]",        False),
    ("dpad_down",    "Press [DOWN]",      False),
    ("dpad_left",    "Press [LEFT]",      False),
    ("dpad_right",   "Press [RIGHT]",     False),
    ("left_stick_x",  "Move [LEFT STICK] horizontally",  True),
    ("left_stick_y",  "Move [LEFT STICK] vertically",    True),
    ("right_stick_x", "Move [RIGHT STICK] horizontally", True),
    ("right_stick_y", "Move [RIGHT STICK] vertically",   True),
    ("south",  "Press [A / SOUTH]",   True),
    ("east",   "Press [B / EAST]",    True),
    ("west",   "Press [X / WEST]",    True),
    ("north",  "Press [Y / NORTH]",   True),
    ("l1",     "Press [L1]",          True),
    ("r1",     "Press [R1]",          True),
    ("l2",     "Press [L2 / LTRIGGER]", True),
    ("r2",     "Press [R2 / RTRIGGER]", True),
    ("l3",     "Press [L3 / LEFT STICK PRESS]", True),
    ("r3",     "Press [R3 / RIGHT STICK PRESS]", True),
    ("select", "Press [SELECT / BACK]", True),
    ("start",  "Press [START]",         True),
    ("home",   "Press [HOME] (or DOWN to skip)", True),
]

DEFAULT_SETTINGS = {
    "button_threshold": 1,
    "axis_threshold": 8192,
    "hat_threshold": 1,
    "trigger_threshold": 128,
}


class RawPad:
    def __init__(self):
        self.fd = None
        devs = sorted(glob.glob("/dev/input/js*"))
        if devs:
            try:
                self.fd = os.open(devs[0], os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                pass
        self._drain_init()

    def _drain_init(self):
        if not self.fd: return
        deadline = 0.4
        while deadline > 0:
            ready, _, _ = select.select([self.fd], [], [], 0.05)
            if not ready:
                deadline -= 0.05
                continue
            try:
                data = os.read(self.fd, 8)
            except OSError:
                break
            if len(data) < 8: continue
            _, _, etype, _ = struct.unpack("IhBB", data)
            if etype & 0x80: continue

    def poll(self):
        if not self.fd: return None
        ready, _, _ = select.select([self.fd], [], [], 0.05)
        if not ready: return None
        try:
            data = os.read(self.fd, 8)
        except OSError:
            return None
        if len(data) < 8: return None
        _, value, etype, number = struct.unpack("IhBB", data)
        if etype & 0x80: return None
        if etype & 0x01:
            return ("button", number, value) if value > 0 else None
        if etype & 0x02:
            return ("axis", number, value) if abs(value) >= 1 else None
        return None


def signature(rule):
    if not rule: return None
    return (rule.get("type"), rule.get("id"), rule.get("sign", 0))


def load_config():
    base = {"version": 1, "settings": dict(DEFAULT_SETTINGS), "inputs": {a: None for a, _, _ in MAPPING_ORDER}}
    try:
        with open(CONFIG_PATH) as f:
            existing = json.load(f)
        if isinstance(existing, dict):
            base["version"] = existing.get("version", 1)
            base["settings"] = existing.get("settings", dict(DEFAULT_SETTINGS))
            if isinstance(existing.get("inputs"), dict):
                for action in base["inputs"]:
                    if action in existing["inputs"]:
                        base["inputs"][action] = existing["inputs"][action]
    except Exception:
        pass
    return base


def build_rule(action, kind, number, value):
    if kind == "button":
        return {"type": "button", "id": number}
    if action in ("left_stick_x", "left_stick_y", "right_stick_x", "right_stick_y"):
        return {"type": "axis", "id": number, "sign": 0}
    if action in ("l2", "r2"):
        return {"type": "axis", "id": number, "sign": 1, "threshold": DEFAULT_SETTINGS["trigger_threshold"]}
    sign = -1 if value < 0 else 1
    return {"type": "axis", "id": number, "sign": sign, "threshold": DEFAULT_SETTINGS["hat_threshold"]}


def draw(stdscr, h, w, title, subtitle, lines, status, error):
    stdscr.erase()
    stdscr.border()
    try:
        stdscr.addstr(0, max(1, (w - len(title)) // 2), title, curses.A_BOLD)
        if subtitle:
            stdscr.addstr(1, max(1, (w - len(subtitle)) // 2), subtitle)
        y = 3
        for ln in lines:
            if y >= h - 4: break
            try: stdscr.addstr(y, 2, ln[: w - 4])
            except curses.error: pass
            y += 1
        if status:
            try: stdscr.addstr(h - 3, max(1, (w - len(status)) // 2), status, curses.A_BOLD)
            except curses.error: pass
        if error:
            try: stdscr.addstr(h - 2, max(1, (w - len(error)) // 2), error, curses.A_BOLD | curses.color_pair(1))
            except curses.error: pass
    except curses.error: pass
    stdscr.refresh()


def main(stdscr):
    curses.curs_set(0)
    curses.start_color()
    curses.init_pair(1, curses.COLOR_RED, -1)
    stdscr.nodelay(True)

    pad = RawPad()
    if not pad.fd:
        raise RuntimeError("No joystick found at /dev/input/js*")

    cfg = load_config()
    inputs = cfg["inputs"]

    used = {}
    for action, rule in inputs.items():
        sig = signature(rule)
        if sig is not None: used[sig] = action

    down_sig = None

    for action, prompt, allow_skip in MAPPING_ORDER:
        error = ""
        while True:
            lines = []
            for a, _, _ in MAPPING_ORDER:
                r = inputs.get(a)
                if r is None: lines.append("  %-14s (not set)" % a)
                else: lines.append("  %-14s %s id=%s" % (a, r.get("type"), r.get("id")))
            
            cur_txt = "current: %s" % json.dumps(inputs.get(action)) if inputs.get(action) else "current: (none)"
            skip_hint = "  |  [DOWN] = skip" if allow_skip else ""
            
            draw(stdscr, stdscr.getmaxyx()[0], stdscr.getmaxyx()[1],
                 "Discadia Controller Config",
                 "Mapping: %s (%s)%s" % (action, cur_txt, skip_hint),
                 lines, prompt, error)

            ev = pad.poll()
            if ev is None:
                key = stdscr.getch()
                if key == 27 or key == ord('q'): return
                continue

            kind, number, value = ev
            rule = build_rule(action, kind, number, value)
            sig = signature(rule)

            if allow_skip and down_sig is not None and sig == down_sig:
                inputs[action] = None
                error = ""
                break

            if sig in used and used[sig] != action:
                error = "ALREADY USED BY '%s'! Press another or [DOWN] to skip." % used[sig]
                continue

            if sig in used and used[sig] == action: del used[sig]
            inputs[action] = rule
            used[sig] = action

            if action == "dpad_down": down_sig = sig
            error = ""
            break

    cfg["inputs"] = inputs
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w") as f:
            json.dump(cfg, f, indent=2)
        saved = True
        err = ""
    except Exception as e:
        saved = False
        err = str(e)

    h, w = stdscr.getmaxyx()
    msg = "Mapping saved to %s" % CONFIG_PATH if saved else "SAVE FAILED: %s" % err
    draw(stdscr, h, w, "Done", msg, [], "Press any button to exit...", "")
    while True:
        if pad.poll() is not None: break
        if stdscr.getch() != -1: break

if __name__ == "__main__":
    try: curses.wrapper(main)
    except RuntimeError as e:
        sys.stderr.write("Error: %s\n" % e)
        sys.exit(1)
    except KeyboardInterrupt: pass
