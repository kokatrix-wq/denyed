use crate::AppState;
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tauri::{AppHandle, Emitter, Manager};

#[derive(Clone, Copy, Default, PartialEq, Serialize)]
pub struct Voice {
    pub muted: bool,
    pub deafened: bool,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Snapshot {
    document_id: String,
    blocked: u32,
    muted: bool,
    deafened: bool,
}

#[derive(Default)]
pub struct Status {
    document: String,
    last: u32,
    cumulative: u32,
    pub voice: Voice,
    pub blocked: u32,
}

pub fn start(app: AppHandle) {
    std::thread::spawn(move || {
        let pending = Arc::new(AtomicBool::new(false));
        let script = format!(
            r#"(() => {{
            if (!({origin})) return null;
            const s = window.__DENYED_STATUS__;
            if (!s) return null;
            return {{
                documentId: String(s.documentId).slice(0, 64),
                blocked: Number(s.blocked) >>> 0,
                muted: s.muted === true,
                deafened: s.deafened === true
            }};
        }})()"#,
            origin = crate::TRUSTED
        );
        while let Some(main) = app.get_webview_window("main") {
            if !pending.swap(true, Ordering::AcqRel) {
                let handle = app.clone();
                let done = pending.clone();
                if main
                    .eval_with_callback(script.as_str(), move |json| {
                        if let Ok(s) = serde_json::from_str::<Snapshot>(&json) {
                            let state = handle.state::<AppState>();
                            update(&handle, &state.status, s, state.telemetry.blocked());
                        }
                        done.store(false, Ordering::Release);
                    })
                    .is_err()
                {
                    pending.store(false, Ordering::Release);
                }
            }
            std::thread::sleep(Duration::from_millis(450));
        }
    });
}

fn update(app: &AppHandle, mutex: &Mutex<Status>, s: Snapshot, native: u32) {
    let mut status = mutex
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    if s.document_id != status.document {
        status.last = 0;
        status.document = s.document_id;
    }
    status.cumulative = status
        .cumulative
        .saturating_add(s.blocked.saturating_sub(status.last));
    status.last = s.blocked;
    let blocked = status.cumulative.saturating_add(native);
    if status.blocked != blocked {
        status.blocked = blocked;
        let _ = app.emit_to("settings", "denyed://privacy", json!({"blocked":blocked}));
    }
    let voice = Voice {
        muted: s.muted,
        deafened: s.deafened,
    };
    if status.voice != voice {
        status.voice = voice;
        let _ = app.emit("denyed://voice-state", voice);
    }
}
