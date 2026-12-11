use std::{
    error::Error,
    io,
    sync::{
        atomic::{AtomicU8, Ordering},
        mpsc::{self, SyncSender},
        Arc, Mutex,
    },
    thread,
    time::{Duration, Instant},
};

use serde_json::{json, Value};
use tauri::AppHandle;

use crate::{config::AppConfig, dispatch};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
#[repr(u8)]
enum HoldMode {
    Ptt = 1,
    Ptm = 2,
}

static ACTIVE_HOLD: AtomicU8 = AtomicU8::new(0);

impl HoldMode {
    fn name(self) -> &'static str {
        match self {
            Self::Ptt => "ptt",
            Self::Ptm => "ptm",
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Action {
    Hold,
    Mute,
    Deafen,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum VoiceEvent {
    Hold { mode: HoldMode, active: bool },
    Mute,
    Deafen,
}

#[derive(Clone, Copy, PartialEq, Eq)]
struct Settings {
    hold: Option<(u16, HoldMode)>,
    mute: Option<u16>,
    deafen: Option<u16>,
    delay: Duration,
}

impl Settings {
    fn action(self, input: u16) -> Option<Action> {
        if self.hold.is_some_and(|(key, _)| key == input) {
            Some(Action::Hold)
        } else if self.mute == Some(input) {
            Some(Action::Mute)
        } else if self.deafen == Some(input) {
            Some(Action::Deafen)
        } else {
            None
        }
    }
}

impl From<&AppConfig> for Settings {
    fn from(config: &AppConfig) -> Self {
        let hold = match config.voice_mode.as_str() {
            "ptt" => parse_binding(&config.hotkeys.ptt).map(|key| (key, HoldMode::Ptt)),
            "ptm" => parse_binding(&config.hotkeys.ptm).map(|key| (key, HoldMode::Ptm)),
            _ => None,
        };
        Self {
            hold,
            mute: parse_binding(&config.hotkeys.mute),
            deafen: parse_binding(&config.hotkeys.deafen),
            delay: Duration::from_millis(u64::from(config.release_delay_ms)),
        }
    }
}

struct Machine {
    settings: Settings,
    hold_down: bool,
    mute_down: bool,
    deafen_down: bool,
    active_mode: Option<HoldMode>,
    release_at: Option<Instant>,
}

impl Machine {
    fn new(settings: Settings) -> Self {
        Self {
            settings,
            hold_down: false,
            mute_down: false,
            deafen_down: false,
            active_mode: None,
            release_at: None,
        }
    }

    fn input(&mut self, input: u16, down: bool, now: Instant) -> Option<VoiceEvent> {
        let action = self.settings.action(input)?;
        let pressed = match action {
            Action::Hold => &mut self.hold_down,
            Action::Mute => &mut self.mute_down,
            Action::Deafen => &mut self.deafen_down,
        };
        if std::mem::replace(pressed, down) == down {
            return None;
        }

        match action {
            Action::Mute => down.then_some(VoiceEvent::Mute),
            Action::Deafen => down.then_some(VoiceEvent::Deafen),
            Action::Hold if down => {
                self.release_at = None;
                let (_, mode) = self.settings.hold?;
                self.active_mode
                    .replace(mode)
                    .is_none()
                    .then_some(VoiceEvent::Hold { mode, active: true })
            }
            Action::Hold if self.settings.delay.is_zero() => self.release(),
            Action::Hold => {
                self.release_at = Some(now + self.settings.delay);
                None
            }
        }
    }

    fn expire(&mut self, now: Instant) -> Option<VoiceEvent> {
        if self.release_at.is_some_and(|deadline| deadline <= now) {
            return self.release();
        }
        None
    }

    fn release(&mut self) -> Option<VoiceEvent> {
        self.release_at = None;
        self.active_mode.take().map(|mode| VoiceEvent::Hold {
            mode,
            active: false,
        })
    }

    fn update(&mut self, settings: Settings) -> Option<VoiceEvent> {
        let release = if self.settings.hold != settings.hold {
            self.hold_down = false;
            self.release()
        } else {
            None
        };
        if self.settings.mute != settings.mute {
            self.mute_down = false;
        }
        if self.settings.deafen != settings.deafen {
            self.deafen_down = false;
        }
        self.settings = settings;
        release
    }
}

const EXTENDED: u16 = 0x100;
const MOUSE4: u16 = 0x200;
const MOUSE5: u16 = 0x201;

pub fn is_supported_binding(code: &str) -> bool {
    parse_binding(code).is_some()
}

fn parse_binding(code: &str) -> Option<u16> {
    if let Some(key) = code.strip_prefix("Key").filter(|key| key.len() == 1) {
        let index = key.as_bytes()[0].checked_sub(b'A')? as usize;
        return [
            0x1e, 0x30, 0x2e, 0x20, 0x12, 0x21, 0x22, 0x23, 0x17, 0x24, 0x25, 0x26, 0x32, 0x31,
            0x18, 0x19, 0x10, 0x13, 0x1f, 0x14, 0x16, 0x2f, 0x11, 0x2d, 0x15, 0x2c,
        ]
        .get(index)
        .copied();
    }
    for (prefix, scans) in [
        (
            "Digit",
            &[0x0b, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0a][..],
        ),
        (
            "Numpad",
            &[0x52, 0x4f, 0x50, 0x51, 0x4b, 0x4c, 0x4d, 0x47, 0x48, 0x49][..],
        ),
    ] {
        if let Some(digit) = code.strip_prefix(prefix).filter(|digit| digit.len() == 1) {
            return scans
                .get(digit.as_bytes()[0].checked_sub(b'0')? as usize)
                .copied();
        }
    }
    if let Some(number) = code
        .strip_prefix('F')
        .filter(|key| !key.starts_with('0') && key.bytes().all(|byte| byte.is_ascii_digit()))
        .and_then(|key| key.parse::<u16>().ok())
    {
        return match number {
            1..=10 => Some(number + 0x3a),
            11..=12 => Some(number + 0x4c),
            13..=23 => Some(number + 0x57),
            24 => Some(0x76),
            _ => None,
        };
    }

    Some(match code {
        "Mouse4" => MOUSE4,
        "Mouse5" => MOUSE5,
        "Escape" => 0x01,
        "Minus" => 0x0c,
        "Equal" => 0x0d,
        "Backspace" => 0x0e,
        "Tab" => 0x0f,
        "BracketLeft" => 0x1a,
        "BracketRight" => 0x1b,
        "Enter" => 0x1c,
        "ControlLeft" => 0x1d,
        "Semicolon" => 0x27,
        "Quote" => 0x28,
        "Backquote" => 0x29,
        "ShiftLeft" => 0x2a,
        "Backslash" => 0x2b,
        "Comma" => 0x33,
        "Period" => 0x34,
        "Slash" => 0x35,
        "ShiftRight" => 0x36,
        "NumpadMultiply" => 0x37,
        "AltLeft" => 0x38,
        "Space" => 0x39,
        "CapsLock" => 0x3a,
        "NumLock" => EXTENDED | 0x45,
        "ScrollLock" => 0x46,
        "NumpadSubtract" => 0x4a,
        "NumpadAdd" => 0x4e,
        "NumpadDecimal" => 0x53,
        "IntlBackslash" => 0x56,
        "IntlRo" => 0x73,
        "IntlYen" => 0x7d,
        "NumpadEnter" => EXTENDED | 0x1c,
        "ControlRight" => EXTENDED | 0x1d,
        "NumpadDivide" => EXTENDED | 0x35,
        "PrintScreen" => EXTENDED | 0x37,
        "AltRight" => EXTENDED | 0x38,
        "Home" => EXTENDED | 0x47,
        "ArrowUp" => EXTENDED | 0x48,
        "PageUp" => EXTENDED | 0x49,
        "ArrowLeft" => EXTENDED | 0x4b,
        "ArrowRight" => EXTENDED | 0x4d,
        "End" => EXTENDED | 0x4f,
        "ArrowDown" => EXTENDED | 0x50,
        "PageDown" => EXTENDED | 0x51,
        "Insert" => EXTENDED | 0x52,
        "Delete" => EXTENDED | 0x53,
        "MetaLeft" => EXTENDED | 0x5b,
        "MetaRight" => EXTENDED | 0x5c,
        "ContextMenu" => EXTENDED | 0x5d,
        _ => return None,
    })
}

fn emit(app: &AppHandle, event: Option<VoiceEvent>) {
    let Some(event) = event else { return };
    if let VoiceEvent::Hold { mode, active } = event {
        ACTIVE_HOLD.store(if active { mode as u8 } else { 0 }, Ordering::Release);
    }
    let handle = app.clone();
    let _ = app.run_on_main_thread(move || deliver(&handle, event));
}

fn deliver(app: &AppHandle, event: VoiceEvent) {
    let (name, data) = match event {
        VoiceEvent::Hold { mode, active } => (
            "denyed://ptt-state",
            json!({ "active": active, "mode": mode.name() }),
        ),
        VoiceEvent::Mute => ("denyed://toggle-mute", Value::Null),
        VoiceEvent::Deafen => ("denyed://toggle-deafen", Value::Null),
    };
    let _ = dispatch(app, name, &data);
}

pub fn replay(app: &AppHandle) {
    let mode = match ACTIVE_HOLD.load(Ordering::Acquire) {
        1 => HoldMode::Ptt,
        2 => HoldMode::Ptm,
        _ => return,
    };
    deliver(app, VoiceEvent::Hold { mode, active: true });
}

pub use native::HotkeyHandle;
use native::Worker;

pub fn start(app: &AppHandle, config: &AppConfig) -> Result<HotkeyHandle, Box<dyn Error>> {
    let settings = Settings::from(config);
    let pending = Arc::new(Mutex::new(settings));
    let worker = Worker::new(app.clone(), Arc::clone(&pending), settings);
    let (ready, result) = mpsc::sync_channel(0);
    thread::Builder::new()
        .name("denyed-hotkeys".into())
        .spawn(move || worker.run(ready))?;
    let thread_id = result.recv()??;
    Ok(HotkeyHandle::new(thread_id, pending))
}

mod native {
    use std::{cell::Cell, ptr::null_mut, sync::atomic::AtomicU32};

    use windows_sys::Win32::{
        Foundation::{LPARAM, LRESULT, WPARAM},
        System::{LibraryLoader::GetModuleHandleW, Threading::GetCurrentThreadId},
        UI::Input::KeyboardAndMouse::{
            GetAsyncKeyState, VK_CONTROL, VK_OEM_COMMA, VK_PAUSE, VK_XBUTTON1, VK_XBUTTON2,
        },
        UI::WindowsAndMessaging::{
            CallNextHookEx, GetMessageW, KillTimer, PeekMessageW, PostThreadMessageW, SetTimer,
            SetWindowsHookExW, UnhookWindowsHookEx, HHOOK, KBDLLHOOKSTRUCT, LLKHF_EXTENDED,
            LLKHF_INJECTED, LLMHF_INJECTED, MSG, MSLLHOOKSTRUCT, PM_NOREMOVE, WH_KEYBOARD_LL,
            WH_MOUSE_LL, WM_APP, WM_KEYDOWN, WM_KEYUP, WM_QUIT, WM_SYSKEYDOWN, WM_SYSKEYUP,
            WM_TIMER, WM_XBUTTONDOWN, WM_XBUTTONUP,
        },
    };

    use super::*;

    const INPUT_MESSAGE: u32 = WM_APP + 1;
    const UPDATE_MESSAGE: u32 = WM_APP + 2;
    const OPEN_SETTINGS_MESSAGE: u32 = WM_APP + 3;
    const VERIFY_HOLD_EVERY: Duration = Duration::from_millis(200);

    thread_local! {
        static WATCH: Cell<Option<Settings>> = const { Cell::new(None) };
        static COMMA_PRESS: Cell<Option<bool>> = const { Cell::new(None) };
    }

    pub struct HotkeyHandle {
        thread_id: AtomicU32,
        pending: Arc<Mutex<Settings>>,
    }

    impl HotkeyHandle {
        pub(super) fn new(thread_id: u32, pending: Arc<Mutex<Settings>>) -> Self {
            Self {
                thread_id: AtomicU32::new(thread_id),
                pending,
            }
        }

        pub fn update(&self, config: &AppConfig) {
            let settings = Settings::from(config);
            let mut pending = self
                .pending
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            if *pending != settings {
                *pending = settings;
                let thread_id = self.thread_id.load(Ordering::Acquire);
                if thread_id != 0 {
                    unsafe { PostThreadMessageW(thread_id, UPDATE_MESSAGE, 0, 0) };
                }
            }
        }

        pub fn shutdown(&self) {
            let thread_id = self.thread_id.swap(0, Ordering::AcqRel);
            if thread_id != 0 {
                unsafe { PostThreadMessageW(thread_id, WM_QUIT, 0, 0) };
            }
        }
    }

    impl Drop for HotkeyHandle {
        fn drop(&mut self) {
            self.shutdown();
        }
    }

    struct Hook(HHOOK);

    impl Drop for Hook {
        fn drop(&mut self) {
            unsafe { UnhookWindowsHookEx(self.0) };
        }
    }

    pub(super) struct Worker {
        app: AppHandle,
        pending: Arc<Mutex<Settings>>,
        machine: Machine,
    }

    impl Worker {
        pub(super) fn new(
            app: AppHandle,
            pending: Arc<Mutex<Settings>>,
            settings: Settings,
        ) -> Self {
            Self {
                app,
                pending,
                machine: Machine::new(settings),
            }
        }

        pub(super) fn run(mut self, ready: SyncSender<io::Result<u32>>) {
            let mut message = MSG::default();
            // The thread must have a message queue before the caller can post commands.
            unsafe { PeekMessageW(&mut message, null_mut(), 0, 0, PM_NOREMOVE) };
            let _hooks = match install_hooks() {
                Ok(hooks) => hooks,
                Err(error) => {
                    let _ = ready.send(Err(error));
                    return;
                }
            };
            WATCH.set(Some(self.machine.settings));
            if ready.send(Ok(unsafe { GetCurrentThreadId() })).is_err() {
                return;
            }

            let mut timer = 0;
            let mut held_key = None::<(u16, i32, Instant)>;
            while unsafe { GetMessageW(&mut message, null_mut(), 0, 0) } > 0 {
                let now = Instant::now();
                let previous_deadline = self.machine.release_at;
                let was_held = self.machine.hold_down;
                emit(&self.app, self.machine.expire(now));
                let event = match message.message {
                    INPUT_MESSAGE => {
                        let scan = message.wParam as u16;
                        let down = message.lParam & 1 != 0;
                        if down && crate::windows::settings_focused() {
                            None
                        } else {
                            let event = self.machine.input(scan, down, now);
                            if !was_held && self.machine.hold_down {
                                let virtual_key = (message.lParam >> 1) as i32;
                                held_key = Some((scan, virtual_key, now + VERIFY_HOLD_EVERY));
                            }
                            event
                        }
                    }
                    UPDATE_MESSAGE => {
                        let settings = *self
                            .pending
                            .lock()
                            .unwrap_or_else(std::sync::PoisonError::into_inner);
                        WATCH.set(Some(settings));
                        self.machine.update(settings)
                    }
                    OPEN_SETTINGS_MESSAGE => {
                        let _ = crate::windows::show_settings(&self.app);
                        None
                    }
                    WM_TIMER if timer != 0 && message.wParam == timer => {
                        // A key-up can be lost when Windows leaves this desktop, for example on lock.
                        if let Some((scan, virtual_key, check_after)) = held_key {
                            if now >= check_after && unsafe { GetAsyncKeyState(virtual_key) } >= 0 {
                                self.machine.input(scan, false, now)
                            } else {
                                None
                            }
                        } else {
                            None
                        }
                    }
                    _ => None,
                };
                emit(&self.app, event);

                if !self.machine.hold_down {
                    held_key = None;
                }
                if previous_deadline != self.machine.release_at
                    || was_held != self.machine.hold_down
                {
                    if timer != 0 {
                        unsafe { KillTimer(null_mut(), timer) };
                        timer = 0;
                    }
                    let delay = self
                        .machine
                        .release_at
                        .map(|deadline| deadline.saturating_duration_since(Instant::now()))
                        .or_else(|| held_key.map(|_| VERIFY_HOLD_EVERY));
                    if let Some(delay) = delay {
                        timer = unsafe {
                            SetTimer(null_mut(), 0, delay.as_millis().max(1) as u32, None)
                        };
                        if timer == 0 {
                            self.machine.hold_down = false;
                            held_key = None;
                            emit(&self.app, self.machine.release());
                        }
                    }
                }
            }
            if timer != 0 {
                unsafe { KillTimer(null_mut(), timer) };
            }
            emit(&self.app, self.machine.release());
        }
    }

    fn install_hooks() -> io::Result<(Hook, Hook)> {
        let module = unsafe { GetModuleHandleW(std::ptr::null()) };
        let keyboard = unsafe { SetWindowsHookExW(WH_KEYBOARD_LL, Some(keyboard_hook), module, 0) };
        if keyboard.is_null() {
            return Err(io::Error::last_os_error());
        }
        let keyboard = Hook(keyboard);
        let mouse = unsafe { SetWindowsHookExW(WH_MOUSE_LL, Some(mouse_hook), module, 0) };
        if mouse.is_null() {
            return Err(io::Error::last_os_error());
        }
        Ok((keyboard, Hook(mouse)))
    }

    fn post_input(key: u16, virtual_key: u32, down: bool) {
        if WATCH
            .get()
            .is_some_and(|settings| settings.action(key).is_some())
        {
            unsafe {
                let data = ((virtual_key as isize) << 1) | isize::from(down);
                PostThreadMessageW(GetCurrentThreadId(), INPUT_MESSAGE, key.into(), data)
            };
        }
    }

    unsafe extern "system" fn keyboard_hook(code: i32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
        if code == 0
            && matches!(
                wparam as u32,
                WM_KEYDOWN | WM_SYSKEYDOWN | WM_KEYUP | WM_SYSKEYUP
            )
        {
            // Win32 supplies a KBDLLHOOKSTRUCT for the lifetime of this HC_ACTION callback.
            let key = unsafe { &*(lparam as *const KBDLLHOOKSTRUCT) };
            if key.flags & LLKHF_INJECTED == 0
                && key.scanCode <= 0xff
                && key.vkCode != u32::from(VK_PAUSE)
            {
                let down = matches!(wparam as u32, WM_KEYDOWN | WM_SYSKEYDOWN);
                if key.vkCode != u32::from(VK_OEM_COMMA) || !settings_shortcut(down) {
                    let extended = if key.flags & LLKHF_EXTENDED != 0 {
                        EXTENDED
                    } else {
                        0
                    };
                    post_input(key.scanCode as u16 | extended, key.vkCode, down);
                }
            }
        }
        unsafe { CallNextHookEx(null_mut(), code, wparam, lparam) }
    }

    fn settings_shortcut(down: bool) -> bool {
        COMMA_PRESS.with(|press| {
            if !down {
                return press.take().unwrap_or(false);
            }
            if let Some(reserved) = press.get() {
                return reserved;
            }
            let reserved = crate::windows::main_focused()
                && unsafe { GetAsyncKeyState(i32::from(VK_CONTROL)) } < 0;
            press.set(Some(reserved));
            if reserved {
                unsafe { PostThreadMessageW(GetCurrentThreadId(), OPEN_SETTINGS_MESSAGE, 0, 0) };
            }
            reserved
        })
    }

    unsafe extern "system" fn mouse_hook(code: i32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
        if code == 0 && matches!(wparam as u32, WM_XBUTTONDOWN | WM_XBUTTONUP) {
            // Win32 supplies an MSLLHOOKSTRUCT for the lifetime of this HC_ACTION callback.
            let mouse = unsafe { &*(lparam as *const MSLLHOOKSTRUCT) };
            if mouse.flags & LLMHF_INJECTED == 0 {
                let down = wparam as u32 == WM_XBUTTONDOWN;
                match mouse.mouseData >> 16 {
                    1 => post_input(MOUSE4, u32::from(VK_XBUTTON1), down),
                    2 => post_input(MOUSE5, u32::from(VK_XBUTTON2), down),
                    _ => {}
                }
            }
        }
        unsafe { CallNextHookEx(null_mut(), code, wparam, lparam) }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn settings(mode: HoldMode, delay: Duration) -> Settings {
        Settings {
            hold: Some((MOUSE4, mode)),
            mute: parse_binding("F9"),
            deafen: parse_binding("F10"),
            delay,
        }
    }

    #[test]
    fn repress_cancels_pending_release_for_both_modes() {
        let t = Instant::now();
        let delay = Duration::from_millis(100);
        for mode in [HoldMode::Ptt, HoldMode::Ptm] {
            let mut machine = Machine::new(settings(mode, delay));
            assert_eq!(
                machine.input(MOUSE4, true, t),
                Some(VoiceEvent::Hold { mode, active: true })
            );
            assert_eq!(machine.input(MOUSE4, true, t), None);
            assert_eq!(machine.input(MOUSE4, false, t), None);
            assert_eq!(machine.input(MOUSE4, true, t + delay / 2), None);
            assert_eq!(machine.expire(t + delay), None);
            assert_eq!(machine.input(MOUSE4, false, t + delay), None);
            assert_eq!(
                machine.expire(t + delay * 2),
                Some(VoiceEvent::Hold {
                    mode,
                    active: false
                })
            );
        }
    }

    #[test]
    fn mode_change_releases_old_hold_and_clears_delayed_release() {
        let mode = HoldMode::Ptt;
        let t = Instant::now();
        let delay = Duration::from_millis(100);
        let mut machine = Machine::new(settings(mode, delay));
        machine.input(MOUSE4, true, t);
        machine.input(MOUSE4, false, t);
        assert_eq!(
            machine.update(settings(HoldMode::Ptm, delay)),
            Some(VoiceEvent::Hold {
                mode,
                active: false
            })
        );
        assert_eq!(machine.expire(t + delay), None);
    }

    #[test]
    fn toggles_fire_once_per_press_and_do_not_change_hold() {
        let mode = HoldMode::Ptm;
        let t = Instant::now();
        let mut machine = Machine::new(settings(mode, Duration::ZERO));
        let mute = parse_binding("F9").expect("F9 has a scan code");
        let deafen = parse_binding("F10").expect("F10 has a scan code");
        machine.input(MOUSE4, true, t);
        assert_eq!(machine.input(mute, true, t), Some(VoiceEvent::Mute));
        assert_eq!(machine.input(mute, true, t), None);
        assert_eq!(machine.input(deafen, true, t), Some(VoiceEvent::Deafen));
        assert_eq!(machine.input(deafen, false, t), None);
        assert_eq!(machine.input(mute, false, t), None);
        assert_eq!(machine.input(mute, true, t), Some(VoiceEvent::Mute));
        assert_eq!(
            machine.input(MOUSE4, false, t),
            Some(VoiceEvent::Hold {
                mode,
                active: false
            })
        );
    }

    #[test]
    fn bindings_use_physical_keys_and_distinguish_extended_keys() {
        assert_eq!(parse_binding("KeyQ"), Some(0x10));
        assert_eq!(parse_binding("F11"), Some(0x57));
        assert_eq!(parse_binding("ArrowLeft"), Some(EXTENDED | 0x4b));
        assert_eq!(parse_binding("Numpad4"), Some(0x4b));
        assert_eq!(parse_binding("Mouse5"), Some(MOUSE5));
        assert_eq!(parse_binding("Ctrl+F1"), None);
    }
}
