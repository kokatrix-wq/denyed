use std::{
    fs, io,
    io::Write,
    path::{Path, PathBuf},
};
use tauri::{AppHandle, Manager};
use winreg::{enums::HKEY_CURRENT_USER, RegKey};

pub fn exe_dir() -> io::Result<PathBuf> {
    std::env::current_exe()?
        .parent()
        .map(Path::to_owned)
        .ok_or_else(|| io::Error::other("Dossier exécutable introuvable"))
}

pub fn data_root(app: &AppHandle, portable: bool) -> Result<PathBuf, String> {
    if portable {
        Ok(exe_dir().map_err(|e| e.to_string())?.join("data"))
    } else {
        app.path()
            .local_data_dir()
            .map(|dir| dir.join("DENYED"))
            .map_err(|e| e.to_string())
    }
}

pub fn set_portable(portable: bool) -> io::Result<()> {
    let flag = exe_dir()?.join("portable.flag");
    if portable {
        fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(flag)?;
    } else if flag.try_exists()? {
        fs::remove_file(flag)?;
    }
    Ok(())
}

pub fn set_autostart(enabled: bool) -> io::Result<()> {
    let (key, _) = RegKey::predef(HKEY_CURRENT_USER)
        .create_subkey(r"Software\Microsoft\Windows\CurrentVersion\Run")?;
    if enabled {
        key.set_value(
            "DENYED",
            &format!("\"{}\"", std::env::current_exe()?.display()),
        )
    } else {
        match key.delete_value("DENYED") {
            Err(err) if err.kind() == io::ErrorKind::NotFound => Ok(()),
            result => result,
        }
    }
}

pub fn prepare(app: &AppHandle, dir: &Path) -> Result<(), Box<dyn std::error::Error>> {
    let resources = app.path().resource_dir()?;
    for folder in ["themes", "plugins"] {
        let target = dir.join(folder);
        fs::create_dir_all(&target)?;
        let source = resources.join(folder);
        if !source.is_dir() {
            continue;
        }
        for entry in fs::read_dir(source)? {
            let entry = entry?;
            if !entry.file_type()?.is_file()
                || entry.path().extension().is_none_or(|ext| ext != "css")
            {
                continue;
            }
            let dst = target.join(entry.file_name());
            if dst.exists() {
                continue;
            }
            let mut file = tempfile::NamedTempFile::new_in(&target)?;
            io::copy(&mut fs::File::open(entry.path())?, &mut file)?;
            match file.persist_noclobber(dst) {
                Err(err) if err.error.kind() == io::ErrorKind::AlreadyExists => (),
                result => {
                    result?;
                }
            }
        }
    }
    Ok(())
}

// The log accepts fixed lifecycle events only. No URLs, IPC payloads or error strings.
pub enum Event {
    Started,
    ConfigSaved,
}
pub fn log(dir: &Path, event: Event) {
    let code = match event {
        Event::Started => "started",
        Event::ConfigSaved => "config-saved",
    };
    if let Ok(mut file) = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(dir.join("app.log"))
    {
        let _ = writeln!(file, "{code}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn logs_only_fixed_lifecycle_codes() {
        let dir = tempfile::tempdir().unwrap();
        log(dir.path(), Event::Started);
        log(dir.path(), Event::ConfigSaved);
        assert_eq!(
            fs::read_to_string(dir.path().join("app.log")).unwrap(),
            "started\nconfig-saved\n"
        );
    }
}
