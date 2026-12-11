mod config;
mod hotkeys;
mod rpc;
mod status;
mod storage;
mod telemetry;
mod themes;
mod tray;
mod windows;

use config::AppConfig;
use serde_json::{json, Value};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use tauri::{AppHandle, Emitter, Manager, State};
use tauri_plugin_notification::NotificationExt;
use tauri_plugin_opener::OpenerExt;

const TRUSTED: &str = "window===window.top && ['https://discord.com','https://ptb.discord.com','https://canary.discord.com'].includes(location.origin)";

pub struct AppState {
    pub config: Mutex<AppConfig>,
    pub data_dir: PathBuf,
    status: Mutex<status::Status>,
    telemetry: Arc<telemetry::TelemetryState>,
    updates: Mutex<()>,
}

fn current(state: &AppState) -> AppConfig {
    state
        .config
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
        .clone()
}

pub fn dispatch(app: &AppHandle, event: &str, detail: &Value) -> Result<(), String> {
    if event == "denyed://ptt-state" {
        app.emit_to("overlay", event, detail)
            .map_err(|e| e.to_string())?;
    }
    let win = app.get_webview_window("main").ok_or("Discord fermé")?;
    let event = serde_json::to_string(event).map_err(|e| e.to_string())?;
    win.eval(format!(
        "if ({TRUSTED}) window.dispatchEvent(new CustomEvent({event},{{detail:{detail}}}));"
    ))
    .map_err(|e| e.to_string())
}

pub fn refresh_themes(app: &AppHandle) -> Result<(), String> {
    let state = app.state::<AppState>();
    let payload = themes::payload(&state.data_dir.join("themes"), &current(&state))?;
    dispatch(app, "denyed://themes", &payload)
}

#[tauri::command]
fn get_config(state: State<'_, AppState>) -> AppConfig {
    current(&state)
}

#[tauri::command]
async fn set_config(app: AppHandle, config: AppConfig) -> Result<(), String> {
    // All filesystem, registry and window changes for an edit run in order.
    let state = app.state::<AppState>();
    let _serial = state
        .updates
        .lock()
        .map_err(|_| "Paramètres indisponibles")?;
    config.validate()?;
    let old = current(&state);
    let themes = themes::payload(&state.data_dir.join("themes"), &config)?;
    let dir = storage::data_root(&app, config.portable)?;
    let moved = old.portable != config.portable;
    let autostart = old.start_with_windows != config.start_with_windows;
    if moved {
        storage::set_portable(config.portable).map_err(|e| e.to_string())?;
    }
    let apply = || -> Result<(), String> {
        if autostart {
            storage::set_autostart(config.start_with_windows).map_err(|e| e.to_string())?;
        }
        if old.overlay != config.overlay {
            windows::set_overlay(&app, &config.overlay).map_err(|e| e.to_string())?;
        }
        config::save(&dir, &config).map_err(|e| e.to_string())
    };
    if let Err(err) = apply() {
        if autostart {
            let _ = storage::set_autostart(old.start_with_windows);
        }
        if moved {
            let _ = storage::set_portable(old.portable);
        }
        if old.overlay != config.overlay {
            let _ = windows::set_overlay(&app, &old.overlay);
        }
        return Err(err);
    }
    *state
        .config
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner) = config.clone();
    app.state::<hotkeys::HotkeyHandle>().update(&config);
    state.telemetry.set_enabled(config.anti_telemetry);
    storage::log(&state.data_dir, storage::Event::ConfigSaved);
    for label in ["settings", "overlay"] {
        app.emit_to(label, "denyed://config", &config)
            .map_err(|e| e.to_string())?;
    }
    dispatch(&app, "denyed://config", &json!(config))?;
    dispatch(&app, "denyed://themes", &themes)
}

#[tauri::command]
fn list_themes(state: State<'_, AppState>) -> Result<Vec<themes::ThemeInfo>, String> {
    themes::list(&state.data_dir.join("themes"))
}

#[tauri::command]
fn open_themes_folder(app: AppHandle, state: State<'_, AppState>) -> Result<(), String> {
    app.opener()
        .open_path(
            state.data_dir.join("themes").to_string_lossy(),
            None::<&str>,
        )
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn reload_themes(app: AppHandle) -> Result<(), String> {
    refresh_themes(&app)
}

#[tauri::command]
fn get_privacy_stats(state: State<'_, AppState>) -> Value {
    json!({"blocked":state.status.lock().unwrap_or_else(std::sync::PoisonError::into_inner).blocked})
}

#[tauri::command]
fn toggle_mute(app: AppHandle) -> Result<(), String> {
    dispatch(&app, "denyed://toggle-mute", &Value::Null)
}

#[tauri::command]
fn toggle_deafen(app: AppHandle) -> Result<(), String> {
    dispatch(&app, "denyed://toggle-deafen", &Value::Null)
}

#[tauri::command]
fn get_voice_state(state: State<'_, AppState>) -> status::Voice {
    state
        .status
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
        .voice
}

#[tauri::command]
fn clear_logs(state: State<'_, AppState>) -> Result<(), String> {
    std::fs::write(state.data_dir.join("app.log"), []).map_err(|e| e.to_string())
}

fn setup(app: &mut tauri::App) -> Result<(), Box<dyn std::error::Error>> {
    let handle = app.handle().clone();
    let portable = storage::exe_dir()?.join("portable.flag").try_exists()?;
    let dir = storage::data_root(&handle, portable)?;
    let mut cfg = config::load(&dir)?;
    cfg.portable = portable;
    storage::prepare(&handle, &dir)?;
    let themes = themes::payload(&dir.join("themes"), &cfg)?;
    let bridge = include_str!("../../dist/bridge.js");
    let init = format!("if ({TRUSTED}) {{window.__DENYED_CONFIG__={};window.__DENYED_THEMES__={themes};\n{bridge}\n}}",serde_json::to_string(&cfg)?);
    let telemetry = Arc::new(telemetry::TelemetryState::new(cfg.anti_telemetry));
    app.manage(AppState {
        config: Mutex::new(cfg.clone()),
        data_dir: dir.clone(),
        telemetry,
        status: Mutex::default(),
        updates: Mutex::default(),
    });
    windows::create_main(&handle, &cfg, &dir, &init)?;
    tray::install(&handle)?;
    windows::set_overlay(&handle, &cfg.overlay)?;
    app.manage(hotkeys::start(&handle, &cfg)?);
    if cfg.rpc && rpc::start(&handle).is_err() {
        let _ = handle
            .notification()
            .builder()
            .title("DENYED")
            .body("Le service Rich Presence est indisponible.")
            .show();
    }
    storage::log(&dir, storage::Event::Started);
    status::start(handle);
    Ok(())
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            let _ = windows::show_main(app);
        }))
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_notification::init())
        .on_page_load(|view, payload| {
            if view.label() == "main"
                && matches!(payload.event(), tauri::webview::PageLoadEvent::Finished)
            {
                let app = view.app_handle();
                if let Some(state) = app.try_state::<AppState>() {
                    let _ = dispatch(app, "denyed://config", &json!(current(&state)));
                    let _ = refresh_themes(app);
                    hotkeys::replay(app);
                    rpc::replay(app);
                }
            }
        })
        .setup(setup)
        .invoke_handler(tauri::generate_handler![
            get_config,
            set_config,
            list_themes,
            open_themes_folder,
            reload_themes,
            get_privacy_stats,
            get_voice_state,
            toggle_mute,
            toggle_deafen,
            clear_logs
        ])
        .build(tauri::generate_context!())
        .expect("initialisation DENYED")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                if let Some(hooks) = app.try_state::<hotkeys::HotkeyHandle>() {
                    hooks.shutdown();
                }
                rpc::stop();
            }
        });
}
