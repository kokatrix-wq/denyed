use std::{
    error::Error,
    path::Path,
    sync::{
        atomic::{AtomicIsize, Ordering},
        Mutex,
    },
};

use tauri::{
    webview::NewWindowResponse, AppHandle, LogicalSize, Manager, UserAttentionType, WebviewUrl,
    WebviewWindow, WebviewWindowBuilder, WindowEvent,
};
use tauri_plugin_opener::OpenerExt;
use windows_sys::Win32::UI::WindowsAndMessaging::GetForegroundWindow;

use crate::{
    config::{AppConfig, OverlayConfig},
    AppState,
};

static SETTINGS_HWND: AtomicIsize = AtomicIsize::new(0);
static MAIN_HWND: AtomicIsize = AtomicIsize::new(0);
static OPEN_SETTINGS_LOCK: Mutex<()> = Mutex::new(());

pub fn create_main(
    app: &AppHandle,
    config: &AppConfig,
    data_dir: &Path,
    init_script: &str,
) -> Result<(), Box<dyn Error>> {
    let host = match config.channel.as_str() {
        "ptb" => "ptb.discord.com",
        "canary" => "canary.discord.com",
        _ => "discord.com",
    };
    let url = format!("https://{host}/app").parse()?;
    let opener = app.clone();
    let blank = "about:blank".parse()?;
    let mut builder = WebviewWindowBuilder::new(app, "main", WebviewUrl::External(blank))
        .title("DENYED")
        .inner_size(1180.0, 780.0)
        .min_inner_size(720.0, 480.0)
        .data_directory(data_dir.join("webview").join("discord"))
        .on_navigation(move |url| {
            if url.as_str() == "about:blank" {
                return true;
            }
            url.scheme() == "https"
                && url.host_str() == Some(host)
                && url.port().is_none()
                && url.username().is_empty()
                && url.password().is_none()
        })
        .on_new_window(move |url, _features| {
            if matches!(url.scheme(), "https" | "http")
                && url.username().is_empty()
                && url.password().is_none()
            {
                let app = opener.clone();
                let _ = opener.run_on_main_thread(move || {
                    let _ = app.opener().open_url(url.as_str(), None::<&str>);
                });
            }
            NewWindowResponse::Deny
        })
        .initialization_script(init_script)
        .disable_drag_drop_handler();

    if !config.gpu {
        builder =
            builder.additional_browser_args("--disable-gpu --disable-features=msWebOOUI,msPdfOOUI");
    }

    let window = builder.build()?;
    MAIN_HWND.store(window.hwnd()?.0 as isize, Ordering::Release);
    let main = window.clone();
    window.on_window_event(move |event| {
        if matches!(event, WindowEvent::Destroyed) {
            MAIN_HWND.store(0, Ordering::Release);
        }
        if let WindowEvent::CloseRequested { api, .. } = event {
            let state = main.state::<AppState>();
            let close_to_tray = state
                .config
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner)
                .close_to_tray;
            if close_to_tray && main.hide().is_ok() {
                api.prevent_close();
            } else {
                main.app_handle().exit(0);
            }
        }
    });
    crate::telemetry::install(&window, app.state::<AppState>().telemetry.clone())?;
    window.navigate(url)?;
    Ok(())
}

pub fn show_main(app: &AppHandle) -> tauri::Result<()> {
    if let Some(window) = app.get_webview_window("main") {
        reveal(&window)?;
        if !main_focused() {
            window.request_user_attention(Some(UserAttentionType::Informational))?;
        }
    }
    Ok(())
}

pub fn show_settings(app: &AppHandle) -> tauri::Result<()> {
    let app = app.clone();
    // Initiate WebView2 creation off the tray event callback to avoid reentry deadlocks.
    std::thread::Builder::new()
        .name("denyed-settings".into())
        .spawn(move || {
            let _guard = OPEN_SETTINGS_LOCK
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            let _ = open_settings(&app);
        })?;
    Ok(())
}

fn open_settings(app: &AppHandle) -> tauri::Result<()> {
    if let Some(window) = app.get_webview_window("settings") {
        return reveal(&window);
    }

    let window =
        WebviewWindowBuilder::new(app, "settings", WebviewUrl::App("settings.html".into()))
            .title("Paramètres DENYED")
            .inner_size(920.0, 675.0)
            .min_inner_size(560.0, 460.0)
            .data_directory(local_profile(app))
            .build()?;
    SETTINGS_HWND.store(window.hwnd()?.0 as isize, Ordering::Release);
    window.on_window_event(|event| {
        if matches!(event, WindowEvent::Destroyed) {
            SETTINGS_HWND.store(0, Ordering::Release);
        }
    });
    Ok(())
}

pub fn settings_focused() -> bool {
    is_focused(&SETTINGS_HWND)
}

pub fn main_focused() -> bool {
    is_focused(&MAIN_HWND)
}

fn is_focused(handle: &AtomicIsize) -> bool {
    let hwnd = handle.load(Ordering::Acquire);
    hwnd != 0 && unsafe { GetForegroundWindow() } as isize == hwnd
}

pub fn set_overlay(app: &AppHandle, config: &OverlayConfig) -> Result<(), Box<dyn Error>> {
    let existing = app.get_webview_window("overlay");
    if !config.enabled {
        if let Some(window) = existing {
            window.hide()?;
        }
        return Ok(());
    }

    let window = match existing {
        Some(window) => window,
        None => WebviewWindowBuilder::new(app, "overlay", WebviewUrl::App("overlay.html".into()))
            .title("Overlay DENYED")
            .data_directory(local_profile(app))
            .inner_size(360.0, 220.0)
            .position(24.0, 24.0)
            .decorations(false)
            .resizable(false)
            .transparent(true)
            .shadow(false)
            .always_on_top(true)
            .skip_taskbar(true)
            .focused(false)
            .focusable(!config.locked)
            .visible(false)
            .build()?,
    };
    // The local page scales its card around the viewport center. Leave room for
    // the transformed controls and shadow so Windows does not clip the overlay.
    let scale = config.scale.max(1.0);
    window.set_size(LogicalSize::new(360.0 * scale, 220.0 * scale))?;
    window.set_ignore_cursor_events(config.locked)?;
    window.set_focusable(!config.locked)?;
    window.show()?;
    Ok(())
}

fn local_profile(app: &AppHandle) -> std::path::PathBuf {
    app.state::<AppState>()
        .data_dir
        .join("webview")
        .join("local")
}

fn reveal(window: &WebviewWindow) -> tauri::Result<()> {
    window.show()?;
    if window.is_minimized()? {
        window.unminimize()?;
    }
    window.set_focus()
}
