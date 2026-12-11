use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::fs;
use std::io::{self, Write};
use std::path::Path;
use tempfile::NamedTempFile;

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(default, rename_all = "camelCase")]
pub struct AppConfig {
    pub version: u32,
    pub channel: String,
    pub start_with_windows: bool,
    pub close_to_tray: bool,
    pub portable: bool,
    pub gpu: bool,
    pub rpc: bool,
    pub voice_mode: String,
    pub hotkeys: Hotkeys,
    pub release_delay_ms: u32,
    pub anti_telemetry: bool,
    pub active_themes: Vec<String>,
    pub quick_css: String,
    pub active_modules: Vec<String>,
    pub overlay: OverlayConfig,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct Hotkeys {
    pub ptt: String,
    pub ptm: String,
    pub mute: String,
    pub deafen: String,
}

impl Default for Hotkeys {
    fn default() -> Self {
        Self {
            ptt: "Mouse4".into(),
            ptm: "Mouse5".into(),
            mute: "F9".into(),
            deafen: "F10".into(),
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct OverlayConfig {
    pub enabled: bool,
    pub locked: bool,
    pub opacity: f64,
    pub scale: f64,
}

impl Default for OverlayConfig {
    fn default() -> Self {
        Self {
            enabled: false,
            locked: true,
            opacity: 0.85,
            scale: 1.0,
        }
    }
}

impl Default for AppConfig {
    fn default() -> Self {
        Self {
            version: 1,
            channel: "stable".into(),
            start_with_windows: false,
            close_to_tray: true,
            portable: false,
            gpu: true,
            rpc: false,
            voice_mode: "free".into(),
            hotkeys: Hotkeys::default(),
            release_delay_ms: 150,
            anti_telemetry: true,
            active_themes: vec![],
            quick_css: String::new(),
            active_modules: vec![],
            overlay: OverlayConfig::default(),
        }
    }
}

impl AppConfig {
    pub fn validate(&self) -> Result<(), String> {
        if self.version != 1
            || !matches!(self.channel.as_str(), "stable" | "ptb" | "canary")
            || !matches!(self.voice_mode.as_str(), "free" | "ptt" | "ptm")
        {
            return Err("Version, canal ou mode vocal inconnu".into());
        }
        let mut keys = HashSet::new();
        for code in [
            &self.hotkeys.ptt,
            &self.hotkeys.ptm,
            &self.hotkeys.mute,
            &self.hotkeys.deafen,
        ] {
            if !crate::hotkeys::is_supported_binding(code) || !keys.insert(code) {
                return Err("Raccourci inconnu ou utilisé deux fois".into());
            }
        }
        if self.release_delay_ms > 5000
            || !(0.1..=1.0).contains(&self.overlay.opacity)
            || !(0.5..=3.0).contains(&self.overlay.scale)
            || self.quick_css.len() > 262144
        {
            return Err("Valeur hors limites".into());
        }
        if self.active_themes.len() > 256
            || self.active_themes.iter().any(|id| {
                let id = id.strip_prefix("plugins:").unwrap_or(id);
                !id.to_ascii_lowercase().ends_with(".css")
                    || id.contains(['/', '\\', ':'])
                    || id.len() > 255
            })
        {
            return Err("Nom de thème invalide".into());
        }
        if self.active_modules.iter().any(|id| {
            !matches!(
                id.as_str(),
                "NoTelemetryUI"
                    | "CleanDiscord"
                    | "ImageTools"
                    | "SilentTyping"
                    | "CopyIds"
                    | "MessageUtilities"
            )
        }) {
            return Err("Module inconnu".into());
        }
        Ok(())
    }
}

pub fn save(dir: &Path, config: &AppConfig) -> io::Result<()> {
    config.validate().map_err(io::Error::other)?;
    fs::create_dir_all(dir)?;
    let mut tmp = NamedTempFile::new_in(dir)?;
    serde_json::to_writer_pretty(tmp.as_file_mut(), config)?;
    tmp.flush()?;
    tmp.as_file().sync_all()?;
    tmp.persist(dir.join("config.json"))?;
    Ok(())
}

pub fn load(dir: &Path) -> io::Result<AppConfig> {
    let path = dir.join("config.json");
    let bytes = match fs::read(&path) {
        Ok(bytes) => bytes,
        Err(e) if e.kind() == io::ErrorKind::NotFound => {
            let config = AppConfig::default();
            save(dir, &config)?;
            return Ok(config);
        }
        Err(e) => return Err(e),
    };
    let document = serde_json::from_slice::<serde_json::Value>(&bytes).ok();
    if document
        .as_ref()
        .and_then(|v| v.get("version"))
        .and_then(|v| v.as_u64())
        .is_some_and(|version| version > 1)
    {
        return Err(io::Error::other("Configuration d'une version ultérieure"));
    }
    if let Some(mut config) = document.and_then(|v| serde_json::from_value::<AppConfig>(v).ok()) {
        let migrated = config.version == 0;
        if migrated {
            config.version = 1;
        }
        if config.validate().is_ok() {
            if migrated {
                save(dir, &config)?;
            }
            return Ok(config);
        }
    }
    let mut backup = tempfile::Builder::new()
        .prefix("config-corrupt-")
        .suffix(".json")
        .tempfile_in(dir)?;
    backup.write_all(&bytes)?;
    backup.as_file().sync_all()?;
    backup.keep()?;
    let config = AppConfig::default();
    save(dir, &config)?;
    Ok(config)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn updates_round_trip_and_replace_existing_file() {
        let dir = tempfile::tempdir().unwrap();
        let initial = load(dir.path()).unwrap();
        let config = AppConfig {
            quick_css: "body {color: red}".into(),
            ..initial
        };
        save(dir.path(), &config).unwrap();
        assert_eq!(config, load(dir.path()).unwrap());
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 1);
    }

    #[test]
    fn invalid_edit_leaves_previous_configuration_on_disk() {
        let dir = tempfile::tempdir().unwrap();
        let saved = load(dir.path()).unwrap();
        let mut invalid = saved.clone();
        invalid.hotkeys.mute = invalid.hotkeys.ptt.clone();
        assert!(save(dir.path(), &invalid).is_err());
        assert_eq!(load(dir.path()).unwrap(), saved);
    }

    #[test]
    fn migrates_version_zero_and_preserves_choices() {
        let dir = tempfile::tempdir().unwrap();
        fs::write(
            dir.path().join("config.json"),
            br#"{"version":0,"channel":"ptb","overlay":{"enabled":true}}"#,
        )
        .unwrap();
        let cfg = load(dir.path()).unwrap();
        assert_eq!(cfg.version, 1);
        assert!(cfg.overlay.enabled);
        assert_eq!(cfg.channel, "ptb");
        assert_eq!(cfg, load(dir.path()).unwrap());
    }

    #[test]
    fn recovers_corrupted_bytes_and_protects_future_versions() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("config.json");
        fs::write(&path, b"{bad").unwrap();
        assert_eq!(load(dir.path()).unwrap(), AppConfig::default());
        assert!(fs::read_dir(dir.path())
            .unwrap()
            .flatten()
            .any(|f| fs::read(f.path()).unwrap() == b"{bad"));
        let future = br#"{"version":42,"voiceMode":{"kind":"future"}}"#;
        fs::write(&path, future).unwrap();
        assert!(load(dir.path()).is_err());
        assert_eq!(fs::read(path).unwrap(), future);
    }
}
