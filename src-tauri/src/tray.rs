use std::error::Error;

use serde::Deserialize;
use serde_json::Value;
use tauri::{
    menu::{Menu, MenuItem, PredefinedMenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Listener,
};
use tauri_plugin_notification::NotificationExt;

use crate::{dispatch, refresh_themes, windows};

#[derive(Deserialize)]
struct VoiceState {
    muted: bool,
    deafened: bool,
}

pub fn install(app: &AppHandle) -> Result<(), Box<dyn Error>> {
    let open = MenuItem::with_id(app, "open", "Ouvrir DENYED", true, None::<&str>)?;
    let mute = MenuItem::with_id(app, "mute", "Couper le micro", true, None::<&str>)?;
    let deafen = MenuItem::with_id(app, "deafen", "Couper le son", true, None::<&str>)?;
    let settings = MenuItem::with_id(app, "settings", "Paramètres", true, None::<&str>)?;
    let themes = MenuItem::with_id(app, "themes", "Recharger les thèmes", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quitter DENYED", true, None::<&str>)?;
    let separator = PredefinedMenuItem::separator(app)?;
    let menu = Menu::with_items(
        app,
        &[&open, &mute, &deafen, &settings, &themes, &separator, &quit],
    )?;

    let mut tray = TrayIconBuilder::with_id("denyed")
        .tooltip("DENYED")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(move |app, event| match event.id().as_ref() {
            "open" => {
                let _ = windows::show_main(app);
            }
            "mute" => {
                let _ = dispatch(app, "denyed://toggle-mute", &Value::Null);
            }
            "deafen" => {
                let _ = dispatch(app, "denyed://toggle-deafen", &Value::Null);
            }
            "settings" => {
                let _ = windows::show_settings(app);
            }
            "themes" => {
                let app = app.clone();
                let _reload = tauri::async_runtime::spawn_blocking(move || {
                    if refresh_themes(&app).is_err() {
                        let _ = app
                            .notification()
                            .builder()
                            .title("DENYED")
                            .body("Impossible de recharger les thèmes.")
                            .show();
                    }
                });
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if matches!(
                event,
                TrayIconEvent::Click {
                    button: MouseButton::Left,
                    button_state: MouseButtonState::Up,
                    ..
                }
            ) {
                let _ = windows::show_main(tray.app_handle());
            }
        });

    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.build(app)?;

    app.listen("denyed://voice-state", move |event| {
        if let Ok(state) = serde_json::from_str::<VoiceState>(event.payload()) {
            let _ = mute.set_text(if state.muted {
                "Rétablir le micro"
            } else {
                "Couper le micro"
            });
            let _ = deafen.set_text(if state.deafened {
                "Rétablir le son"
            } else {
                "Couper le son"
            });
        }
    });

    Ok(())
}
