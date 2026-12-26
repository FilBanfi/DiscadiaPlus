#!/usr/bin/env python3
# Discadia Store - Python Edition (Zero dependencies, runs directly from CD)

import os
import sys
import struct
import curses
import subprocess
import select
import glob

# --- EMULATOR CONFIGURATION ---
# Only packages available in official Debian ARM repositories are included.
# (Name, Package, Tag, Curses color constant)
EMULATORS = [
    ("NES (fceux)", "fceux", "Light", curses.COLOR_GREEN),
    ("SNES (snes9x)", "snes9x", "Light", curses.COLOR_GREEN),
    ("GB/GBC (gambatte)", "gambatte", "Light", curses.COLOR_GREEN),
    ("GBA (mgba)", "mgba-sdl", "Light", curses.COLOR_GREEN),
    ("Atari 2600 (stella)", "stella", "Light", curses.COLOR_GREEN),
    ("Commodore 64 (vice)", "vice", "Light", curses.COLOR_GREEN),
    ("PlayStation 1 (pcsxr)", "pcsxr", "Light", curses.COLOR_GREEN),
    ("MS-DOS (dosbox)", "dosbox", "Medium", curses.COLOR_YELLOW),
    ("Arcade (FBNeo)", "fbneo", "Medium", curses.COLOR_YELLOW),
    ("Arcade (MAME)", "mame", "Medium", curses.COLOR_YELLOW),
    ("Amiga (uae)", "uae", "Medium", curses.COLOR_YELLOW),
    ("Nintendo 64 (mupen64plus)", "mupen64plus", "Heavy", curses.COLOR_RED),
    ("Dreamcast (flycast)", "flycast", "Heavy", curses.COLOR_RED),
]

# Map color constant -> color_pair number
COLOR_TO_PAIR = {
    curses.COLOR_GREEN: 1,
    curses.COLOR_YELLOW: 2,
    curses.COLOR_RED: 3,
}

# --- CONTROLLER READING (Linux Joystick API) ---
class Joystick:
    def __init__(self):
        self.devices = sorted(glob.glob('/dev/input/js*'))
        self.fd = None
        if self.devices:
            try:
                self.fd = os.open(self.devices[0], os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                pass

    def poll(self):
        if not self.fd:
            return None
        # Use select to avoid blocking the thread
        ready, _, _ = select.select([self.fd], [], [], 0.05)
        if ready:
            try:
                data = os.read(self.fd, 8)
                # struct js_event: time (uint32), value (int16), type (uint8), number (uint8)
                time, value, ev_type, number = struct.unpack('IhBB', data)
                return ev_type, number, value
            except OSError:
                pass
        return None

# --- MAIN LOGIC ---
def run_command(cmd, log_window, max_lines):
    """Execute a command and show output in real-time in the log window."""
    log_window.clear()
    log_window.border()
    log_window.refresh()
    
    process = subprocess.Popen(
        cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, 
        text=True, bufsize=1
    )
    
    logs = []
    stdout_fd = process.stdout.fileno()
    
    while True:
        # Use select to avoid blocking if command produces no output
        ready, _, _ = select.select([stdout_fd], [], [], 0.1)
        if ready:
            line = process.stdout.readline()
            if line:
                logs.append(line.strip())
                # Keep logs list manageable
                if len(logs) > 100:
                    logs.pop(0)
                
                log_window.erase()
                log_window.border()
                
                # FIX: Only draw lines that fit in the window
                win_h, win_w = log_window.getmaxyx()
                visible_logs = logs[-(win_h - 2):] # -2 for top/bottom border
                
                for i, l in enumerate(visible_logs):
                    try:
                        # -3 for left border, right border, and null terminator safety
                        log_window.addstr(i + 1, 1, l[:win_w-3])
                    except curses.error:
                        pass
                log_window.refresh()
        
        # Check if process is finished
        if process.poll() is not None:
            # Read any remaining lines
            remaining = process.stdout.read()
            if remaining:
                for line in remaining.strip().split('\n'):
                    if line:
                        logs.append(line)
            break
            
    return process.returncode

def main(stdscr):
    # Setup Curses
    curses.curs_set(0)  # Hide cursor
    curses.start_color()
    curses.use_default_colors()
    
    # Initialize color pairs for tags
    curses.init_pair(1, curses.COLOR_GREEN, -1)
    curses.init_pair(2, curses.COLOR_YELLOW, -1)
    curses.init_pair(3, curses.COLOR_RED, -1)
    curses.init_pair(4, curses.COLOR_CYAN, -1)
    curses.init_pair(5, curses.COLOR_BLACK, curses.COLOR_WHITE)

    js = Joystick()
    selected = 0
    total_items = 2 + len(EMULATORS) + 1
    
    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()
        
        # Header
        title = " Discadia Store v0.1.0 "
        try:
            stdscr.addstr(0, 0, "─" * w)
            stdscr.addstr(0, max(0, (w - len(title)) // 2), title, curses.color_pair(5) | curses.A_BOLD)
        except curses.error:
            pass
        
        # Menu List
        menu_y = 2
        items = [
            ("System Update (Debian)", curses.color_pair(4)),
            ("Update Discadia", curses.color_pair(4)),
        ]
        # Convert color constants to color_pair
        for name, pkg, tag, color_const in EMULATORS:
            color_pair = curses.color_pair(COLOR_TO_PAIR.get(color_const, 0))
            items.append((f"[{tag}] {name}", color_pair))
        items.append(("Exit Store", curses.color_pair(3)))
        
        for i, (text, color) in enumerate(items):
            y = menu_y + i
            if y >= h - 3:
                break  # Avoid writing beyond footer
            
            try:
                if i == selected:
                    stdscr.addstr(y, 2, f">> {text} <<", curses.color_pair(5) | curses.A_BOLD)
                else:
                    stdscr.addstr(y, 2, f"   {text}", color)
            except curses.error:
                pass
                
        # Footer
        try:
            stdscr.addstr(h - 2, 0, "─" * w)
            footer = " Up/Down: Nav | A: Select | B: Exit "
            stdscr.addstr(h - 1, max(0, (w - len(footer)) // 2), footer, curses.color_pair(5))
        except curses.error:
            pass
        stdscr.refresh()
        
        # --- INPUT HANDLING ---
        action = None
        
        # Keyboard (for SSH debug)
        stdscr.timeout(50)
        key = stdscr.getch()
        if key == curses.KEY_UP:
            selected = (selected - 1) % total_items
        elif key == curses.KEY_DOWN:
            selected = (selected + 1) % total_items
        elif key in (curses.KEY_ENTER, 10, 13):
            action = selected
        elif key == 27 or key == ord('q'):  # ESC or q
            break
            
        # Controller
        ev = js.poll()
        if ev:
            ev_type, number, value = ev
            if ev_type == 1:  # Button pressed
                if number == 0 and value == 32767:  # A (South)
                    action = selected
                elif number == 1 and value == 32767:  # B (East)
                    break
            elif ev_type == 2:  # Axes
                if number == 1:  # Left Stick Y
                    if value < -16000:
                        selected = (selected - 1) % total_items
                    elif value > 16000:
                        selected = (selected + 1) % total_items

        # --- EXECUTE ACTION ---
        if action is not None:
            log_win = curses.newwin(h - 6, w - 4, 3, 2)
            log_win.border()
            log_win.refresh()
            
            cmd = ""
            if action == 0:
                cmd = "sudo apt update && sudo apt upgrade -y && sudo apt autoremove -y"
            elif action == 1:
                cmd = "cd ~/Discadia && git pull && cargo build --release && sudo cp target/release/discadia /usr/local/bin/discadia"
            elif action < 2 + len(EMULATORS):
                pkg = EMULATORS[action - 2][1]
                cmd = f"sudo apt install -y {pkg}"
            else:
                break  # Exit
                
            # Execute and show log
            return_code = run_command(cmd, log_win, h - 8)
            
            # Result screen
            stdscr.clear()
            stdscr.border()
            msg = "SUCCESS" if return_code == 0 else "FAILED"
            color = curses.color_pair(1) if return_code == 0 else curses.color_pair(3)
            
            try:
                stdscr.addstr(h//2 - 1, max(0, (w - len(msg))//2), msg, color | curses.A_BOLD)
                # String is 30 chars
                stdscr.addstr(h//2 + 1, max(0, (w - 30)//2), "Press any button to continue...", curses.color_pair(5))
            except curses.error:
                pass
            stdscr.refresh()
            
            # Wait for input
            while True:
                stdscr.timeout(100)
                if stdscr.getch() != -1:
                    break
                ev = js.poll()
                if ev and ev[0] == 1 and ev[2] == 32767:
                    break  # Any button
                
            selected = 0  # Reset selection

if __name__ == "__main__":
    try:
        curses.wrapper(main)
    except KeyboardInterrupt:
        pass
