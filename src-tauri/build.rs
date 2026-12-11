fn main() {
    const COMMANDS: &[&str] = &[
        "get_config",
        "set_config",
        "list_themes",
        "open_themes_folder",
        "reload_themes",
        "get_privacy_stats",
        "clear_logs",
        "get_voice_state",
        "toggle_mute",
        "toggle_deafen",
    ];
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .app_manifest(tauri_build::AppManifest::new().commands(COMMANDS)),
    )
    .expect("build Tauri manifest");
}
