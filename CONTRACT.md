# DENYED v2 IPC

AppConfig JSON uses camelCase. The defaults are shown below.

```json
{"version":1,"channel":"stable","startWithWindows":false,"closeToTray":true,"portable":false,"gpu":true,"rpc":false,"voiceMode":"free","hotkeys":{"ptt":"Mouse4","ptm":"Mouse5","mute":"F9","deafen":"F10"},"releaseDelayMs":150,"antiTelemetry":true,"activeThemes":[],"quickCss":"","activeModules":[],"overlay":{"enabled":false,"locked":true,"opacity":0.85,"scale":1.0}}
```

Channels stable/ptb/canary. Voice modes free/ptt/ptm. Keyboard codes follow KeyboardEvent.code plus Mouse4/Mouse5. Module identifiers NoTelemetryUI, CleanDiscord, ImageTools, SilentTyping, CopyIds, MessageUtilities.

Local settings and overlay pages use window.__TAURI__.core.invoke and event.listen. Commands get_config(), set_config({config}), list_themes() -> [{id,name,author,version,description}], open_themes_folder(), reload_themes(), get_privacy_stats() -> {blocked:number}, clear_logs(). The overlay can invoke get_config(), get_voice_state() -> {muted,deafened}, toggle_mute(), and toggle_deafen(). Local events denyed://config (full object), denyed://voice-state ({muted,deafened}), denyed://privacy ({blocked}), and denyed://ptt-state ({active,mode}) on the overlay. 

Discord receives DOM CustomEvents only. denyed://config (full object), denyed://themes ({themes:[{id,css}],quickCss}), denyed://ptt-state ({active:boolean,mode:"ptt"|"ptm"}), denyed://toggle-mute and denyed://toggle-deafen (no payload), denyed://activity (activity object). Rust eval dispatch must guard location.protocol and exact Discord channel hostname. No remote native command permissions. Discord polling snapshot via window.__DENYED_STATUS__ = {documentId:string,blocked:number,muted:boolean,deafened:boolean}. The native side only reads bounded primitive values. Initial config/themes passed to initialization script as window.__DENYED_CONFIG__ and window.__DENYED_THEMES__. 

Rust AppState fields config: Mutex<AppConfig>, data_dir: PathBuf. Rust AppConfig uses snake_case field names, strings for channel/voice_mode, Hotkeys and OverlayConfig structs. All config types Clone, Serialize, Deserialize. Windows labels main/settings/overlay. dist/settings.html and dist/overlay.html; generated bridge script dist/bridge.js. Config changes affecting GPU/channel/portable/RPC apply at restart.

A CSS filename identifies an installed theme. A declarative plugin uses plugins:<filename>. Both lists use activeThemes. Installed data lives in %LOCALAPPDATA%/DENYED. A portable.flag beside the binary selects the adjacent data folder on startup.