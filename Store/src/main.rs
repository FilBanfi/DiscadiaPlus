// Discadia Store - Companion App for System & Emulator Management
// Compile for Pi 3B: cargo build --release --target armv7-unknown-linux-gnueabihf

use crossterm::{
    event::{self, Event, KeyCode},
    execute,
    terminal::{disable_raw_mode, enable_raw_mode, EnterAlternateScreen, LeaveAlternateScreen},
};
use gilrs::Gilrs;
use ratatui::{
    backend::CrosstermBackend,
    layout::{Alignment, Constraint, Direction, Layout},
    style::{Color, Modifier, Style},
    text::{Line, Span},
    widgets::{Block, Borders, List, ListItem, ListState, Paragraph},
    Terminal,
};
use std::collections::VecDeque;
use std::io::{self, BufRead, Stdout};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

// --- DATA ---

#[derive(Clone)]
struct Emulator {
    name: &'static str,
    package: &'static str,
    tag: &'static str,
    color: Color,
}

const EMULATORS: [Emulator; 16] = [
    // Light
    Emulator { name: "NES (fceux)", package: "fceux", tag: "Light", color: Color::Green },
    Emulator { name: "SNES (snes9x)", package: "snes9x", tag: "Light", color: Color::Green },
    Emulator { name: "GB/GBC (gambatte)", package: "gambatte", tag: "Light", color: Color::Green },
    Emulator { name: "GBA (mgba)", package: "mgba-sdl", tag: "Light", color: Color::Green },
    Emulator { name: "Master System", package: "picodrive", tag: "Light", color: Color::Green },
    Emulator { name: "Mega Drive", package: "genesis-plus-gx", tag: "Light", color: Color::Green },
    Emulator { name: "Atari 2600", package: "stella", tag: "Light", color: Color::Green },
    Emulator { name: "Atari 7800", package: "prosystem", tag: "Light", color: Color::Green },
    Emulator { name: "Commodore 64", package: "vice", tag: "Light", color: Color::Green },
    Emulator { name: "PlayStation 1", package: "pcsxr", tag: "Light", color: Color::Green },
    // Medium
    Emulator { name: "Amiga", package: "uae4arm", tag: "Medium", color: Color::Yellow },
    Emulator { name: "MS-DOS", package: "dosbox", tag: "Medium", color: Color::Yellow },
    Emulator { name: "Arcade (FBNeo)", package: "fbneo", tag: "Medium", color: Color::Yellow },
    Emulator { name: "Arcade (MAME)", package: "mame2003", tag: "Medium", color: Color::Yellow },
    // Heavy
    Emulator { name: "Nintendo 64", package: "mupen64plus", tag: "Heavy", color: Color::Red },
    Emulator { name: "Dreamcast", package: "reicast", tag: "Heavy", color: Color::Red },
];

enum AppState {
    Menu,
    Installing { desc: String, logs: Arc<Mutex<VecDeque<String>>>, is_done: Arc<AtomicBool> },
    Completed { msg: String, success: bool },
}

// --- MAIN ---

fn main() {
    enable_raw_mode().expect("Failed to enable raw mode");
    let mut stdout = io::stdout();
    execute!(stdout, EnterAlternateScreen).expect("Failed to enter alternate screen");
    let backend = CrosstermBackend::new(stdout);
    let mut terminal = Terminal::new(backend).expect("Failed to create terminal");

    let mut gilrs = Gilrs::new().expect("Failed to init gilrs");
    let mut state = AppState::Menu;
    let mut list_state = ListState::default();
    list_state.select(Some(0));

    let total_items = 2 + EMULATORS.len() + 1;

    loop {
        let mut action: Option<usize> = None;

        // Keyboard input
        if event::poll(Duration::from_millis(50)).unwrap_or(false) {
            if let Ok(Event::Key(key)) = event::read() {
                match key.code {
                    KeyCode::Up => move_selection(&mut list_state, total_items, -1),
                    KeyCode::Down => move_selection(&mut list_state, total_items, 1),
                    KeyCode::Enter => action = list_state.selected(),
                    KeyCode::Esc | KeyCode::Char('q') => {
                        if matches!(state, AppState::Menu) { break; }
                    }
                    _ => {}
                }
            }
        }

        // Controller input (gilrs 0.10)
        while let Some(gilrs::Event { event, .. }) = gilrs.next_event() {
            match event {
                gilrs::Event::ButtonPressed(gilrs::Button::DPadUp, _) => {
                    move_selection(&mut list_state, total_items, -1);
                }
                gilrs::Event::ButtonPressed(gilrs::Button::DPadDown, _) => {
                    move_selection(&mut list_state, total_items, 1);
                }
                gilrs::Event::ButtonPressed(gilrs::Button::South, _) => {
                    action = list_state.selected();
                }
                gilrs::Event::ButtonPressed(gilrs::Button::East, _) => {
                    if matches!(state, AppState::Menu) { break; }
                }
                _ => {}
            }
        }

        // State machine
        match &state {
            AppState::Menu => {
                if let Some(idx) = action {
                    if idx == 0 {
                        start_installation(&mut state, "Updating System...", "sudo apt update && sudo apt upgrade -y && sudo apt autoremove -y");
                    } else if idx == 1 {
                        start_installation(&mut state, "Updating Discadia...", "cd /home/pi/Discadia && git pull && cargo build --release && sudo cp target/release/discadia /usr/local/bin/discadia");
                    } else if idx < 2 + EMULATORS.len() {
                        let emu = &EMULATORS[idx - 2];
                        start_installation(&mut state, &format!("Installing {}...", emu.name), &format!("sudo apt install -y {}", emu.package));
                    } else {
                        break;
                    }
                }
            }
            AppState::Installing { is_done, logs, .. } => {
                if is_done.load(Ordering::Relaxed) {
                    let success = check_last_log_success(logs);
                    state = AppState::Completed {
                        msg: "Operation completed.".to_string(),
                        success,
                    };
                }
            }
            AppState::Completed { .. } => {
                if action.is_some() {
                    state = AppState::Menu;
                    list_state.select(Some(0));
                }
            }
        }

        // Draw
        terminal.draw(|f| {
            match &state {
                AppState::Menu => draw_menu(f, &mut list_state),
                AppState::Installing { desc, logs, .. } => draw_installing(f, desc, logs),
                AppState::Completed { msg, success } => draw_completed(f, msg, *success),
            }
        }).expect("Failed to draw");
    }

    disable_raw_mode().expect("Failed to disable raw mode");
    execute!(io::stdout(), LeaveAlternateScreen).expect("Failed to leave screen");
}

// --- HELPERS ---

fn move_selection(state: &mut ListState, total: usize, delta: i32) {
    let i = state.selected().unwrap_or(0);
    let new_i = if delta < 0 {
        if i == 0 { total - 1 } else { i - 1 }
    } else {
        if i >= total - 1 { 0 } else { i + 1 }
    };
    state.select(Some(new_i));
}

fn check_last_log_success(logs: &Arc<Mutex<VecDeque<String>>>) -> bool {
    if let Ok(lock) = logs.lock() {
        if let Some(last) = lock.back() {
            return !last.to_lowercase().contains("error") && !last.to_lowercase().contains("failed");
        }
    }
    true
}

fn start_installation(state: &mut AppState, desc: &str, cmd: &str) {
    let logs: Arc<Mutex<VecDeque<String>>> = Arc::new(Mutex::new(VecDeque::new()));
    let is_done: Arc<AtomicBool> = Arc::new(AtomicBool::new(false));

    let logs_clone = logs.clone();
    let is_done_clone = is_done.clone();
    let cmd_string = cmd.to_string();

    thread::spawn(move || {
        let mut child = Command::new("sh")
            .arg("-c")
            .arg(&cmd_string)
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn();

        if let Ok(mut child) = child {
            let stdout = child.stdout.take().unwrap();
            let stderr = child.stderr.take().unwrap();

            let out_handle = thread::spawn(move || {
                for line in io::BufReader::new(stdout).lines() {
                    if let Ok(l) = line {
                        if let Ok(mut lock) = logs_clone.lock() {
                            lock.push_back(l);
                            if lock.len() > 100 { lock.pop_front(); }
                        }
                    }
                }
            });

            let err_handle = thread::spawn(move || {
                for line in io::BufReader::new(stderr).lines() {
                    if let Ok(l) = line {
                        if let Ok(mut lock) = logs_clone.lock() {
                            lock.push_back(format!("ERR: {}", l));
                            if lock.len() > 100 { lock.pop_front(); }
                        }
                    }
                }
            });

            let _ = out_handle.join();
            let _ = err_handle.join();
            let _ = child.wait();
        } else {
            if let Ok(mut lock) = logs_clone.lock() {
                lock.push_back("FATAL: Failed to start command.".to_string());
            }
        }
        is_done_clone.store(true, Ordering::Relaxed);
    });

    *state = AppState::Installing {
        desc: desc.to_string(),
        logs,
        is_done,
    };
}

// --- UI ---

fn draw_menu(f: &mut ratatui::Frame, state: &mut ListState) {
    let chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([Constraint::Length(3), Constraint::Min(0), Constraint::Length(3)])
        .split(f.area());

    let header = Paragraph::new("Discadia Store v0.1.0")
        .style(Style::default().fg(Color::White).add_modifier(Modifier::BOLD))
        .block(Block::default().borders(Borders::ALL).border_style(Style::default().fg(Color::White)));
    f.render_widget(header, chunks[0]);

    let mut items: Vec<ListItem> = Vec::new();
    items.push(ListItem::new(Line::from(Span::styled("System Update (Debian)", Style::default().fg(Color::Cyan)))));
    items.push(ListItem::new(Line::from(Span::styled("Update Discadia", Style::default().fg(Color::Cyan)))));

    for emu in &EMULATORS {
        let style = Style::default().fg(emu.color);
        items.push(ListItem::new(Line::from(Span::styled(format!("[{}] {}", emu.tag, emu.name), style))));
    }

    items.push(ListItem::new(Line::from(Span::styled("Exit Store", Style::default().fg(Color::Red)))));

    let list = List::new(items)
        .block(Block::default().borders(Borders::ALL).title(" Select Package ").border_style(Style::default().fg(Color::White)))
        .highlight_style(Style::default().bg(Color::White).fg(Color::Black).add_modifier(Modifier::BOLD))
        .highlight_symbol(">> ");

    f.render_stateful_widget(list, chunks[1], state);

    let footer = Paragraph::new("Up/Down: Nav | A: Select | B: Exit")
        .alignment(Alignment::Center)
        .block(Block::default().borders(Borders::ALL).border_style(Style::default().fg(Color::White)));
    f.render_widget(footer, chunks[2]);
}

fn draw_installing(f: &mut ratatui::Frame, desc: &str, logs: &Arc<Mutex<VecDeque<String>>>) {
    let chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([Constraint::Length(3), Constraint::Min(0), Constraint::Length(3)])
        .split(f.area());

    let header = Paragraph::new(format!("Installing: {}", desc))
        .style(Style::default().fg(Color::Yellow).add_modifier(Modifier::BOLD))
        .block(Block::default().borders(Borders::ALL).border_style(Style::default().fg(Color::Yellow)));
    f.render_widget(header, chunks[0]);

    let log_lock = logs.lock().unwrap();
    let log_text: Vec<Line> = log_lock.iter().map(|l| Line::from(Span::raw(l.clone()))).collect();
    let scroll = log_text.len().saturating_sub(chunks[1].height as usize).saturating_sub(2);

    let log_widget = Paragraph::new(log_text)
        .block(Block::default().borders(Borders::ALL).title(" Output ").border_style(Style::default().fg(Color::White)))
        .scroll((scroll as u16, 0));
    f.render_widget(log_widget, chunks[1]);

    let footer = Paragraph::new("Please wait...")
        .alignment(Alignment::Center)
        .block(Block::default().borders(Borders::ALL).border_style(Style::default().fg(Color::White)));
    f.render_widget(footer, chunks[2]);
}

fn draw_completed(f: &mut ratatui::Frame, msg: &str, success: bool) {
    let chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([Constraint::Length(3), Constraint::Min(0), Constraint::Length(3)])
        .split(f.area());

    let status_text = if success { "SUCCESS" } else { "FAILED" };
    let status_color = if success { Color::Green } else { Color::Red };

    let content = Paragraph::new(vec![
        Line::from(""),
        Line::from(Span::styled(status_text, Style::default().fg(status_color).add_modifier(Modifier::BOLD))),
        Line::from(""),
        Line::from(Span::styled(msg, Style::default().fg(Color::White))),
        Line::from(""),
        Line::from(Span::styled("Press any button to return...", Style::default().fg(Color::White))),
    ])
    .alignment(Alignment::Center)
    .block(Block::default().borders(Borders::ALL).border_style(Style::default().fg(status_color)));
    f.render_widget(content, chunks[1]);
}
