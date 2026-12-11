use percent_encoding::percent_decode_str;
use std::sync::{
    atomic::{AtomicBool, AtomicU32, Ordering},
    Arc,
};
use tauri::{Runtime, Url, WebviewWindow};
use webview2_com::{
    CoTaskMemPWSTR, Microsoft::Web::WebView2::Win32::*, PermissionRequestedEventHandler,
    ScreenCaptureStartingEventHandler, WebResourceRequestedEventHandler,
};
use windows_core::{w, Interface, PWSTR};

pub struct TelemetryState {
    enabled: AtomicBool,
    blocked: AtomicU32,
}

impl TelemetryState {
    pub fn new(enabled: bool) -> Self {
        Self {
            enabled: AtomicBool::new(enabled),
            blocked: AtomicU32::new(0),
        }
    }

    pub fn set_enabled(&self, enabled: bool) {
        self.enabled.store(enabled, Ordering::Relaxed);
    }

    pub fn blocked(&self) -> u32 {
        self.blocked.load(Ordering::Relaxed)
    }

    fn record_block(&self) {
        let mut count = self.blocked();
        while let Some(next) = count.checked_add(1) {
            match self.blocked.compare_exchange_weak(
                count,
                next,
                Ordering::Relaxed,
                Ordering::Relaxed,
            ) {
                Ok(_) => break,
                Err(current) => count = current,
            }
        }
    }
}

fn discord_host(host: &str) -> bool {
    matches!(
        host,
        "discord.com" | "ptb.discord.com" | "canary.discord.com"
    )
}

fn discord_origin(url: &Url) -> bool {
    url.scheme() == "https"
        && url.port().is_none()
        && url.username().is_empty()
        && url.password().is_none()
        && url.host_str().is_some_and(discord_host)
}

fn read_uri(
    get: impl FnOnce(*mut PWSTR) -> windows_core::Result<()>,
) -> windows_core::Result<CoTaskMemPWSTR<'static>> {
    let mut raw = PWSTR::null();
    let result = get(&mut raw);
    let uri = CoTaskMemPWSTR::from(raw);
    result.map(|()| uri)
}

pub fn is_telemetry_url(input: &str) -> bool {
    let Ok(url) = Url::parse(input) else {
        return false;
    };
    if !matches!(url.scheme(), "http" | "https") {
        return false;
    }
    let Some(host) = url.host_str() else {
        return false;
    };
    let host = host.strip_suffix('.').unwrap_or(host);
    if host == "sentry.io" || host.ends_with(".sentry.io") || host == "sentry.discord.tools" {
        return true;
    }
    if !discord_host(host) {
        return false;
    }

    let path = percent_decode_str(url.path()).decode_utf8_lossy();
    let mut segments = path.split('/').skip(1);
    let mut route = segments.next();
    if route == Some("api") {
        route = segments.next();
        if route
            .and_then(|part| part.strip_prefix('v'))
            .is_some_and(|version| {
                !version.is_empty() && version.bytes().all(|byte| byte.is_ascii_digit())
            })
        {
            route = segments.next();
        }
    }
    matches!(route, Some("science" | "metrics" | "track" | "analytics"))
}

pub fn install<R: Runtime>(
    window: &WebviewWindow<R>,
    state: Arc<TelemetryState>,
) -> tauri::Result<()> {
    let (result, installed) = std::sync::mpsc::channel();
    window.with_webview(move |platform| {
        let _ = result.send(install_handlers(platform, state).is_ok());
    })?;
    // create_main calls this on Tauri's UI thread, where with_webview is
    // synchronous. Reject other callers without waiting on the UI thread.
    if installed.try_recv() != Ok(true) {
        return Err(
            std::io::Error::other("WebView2 telemetry or permission handler setup failed").into(),
        );
    }
    Ok(())
}

fn install_handlers(
    platform: tauri::webview::PlatformWebview,
    state: Arc<TelemetryState>,
) -> windows_core::Result<()> {
    // The controller and environment belong to this UI thread. Event handlers
    // are retained by WebView2 for the lifetime of the client webview.
    unsafe {
        let webview = platform.controller().CoreWebView2()?;
        let environment = platform.environment();
        let request_handler = WebResourceRequestedEventHandler::create(Box::new(move |_, args| {
            let Some(args) = args else { return Ok(()) };
            if !state.enabled.load(Ordering::Relaxed) {
                return Ok(());
            }
            let request = args.Request()?;
            let uri = read_uri(|value| request.Uri(value))?;
            if !is_telemetry_url(&uri.to_string()) {
                return Ok(());
            }
            let response = environment.CreateWebResourceResponse(
                None,
                204,
                w!("No Content"),
                w!("Cache-Control: no-store\r\n"),
            )?;
            args.SetResponse(&response)?;
            state.record_block();
            Ok(())
        }));
        let mut request_token = 0;
        webview.add_WebResourceRequested(&request_handler, &mut request_token)?;
        // The newer overload includes iframe and service-worker requests.
        // Keep document filtering on older supported WebView2 runtimes.
        let filter = if let Ok(extended) = webview.cast::<ICoreWebView2_22>() {
            extended.AddWebResourceRequestedFilterWithRequestSourceKinds(
                w!("*"),
                COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL,
                COREWEBVIEW2_WEB_RESOURCE_REQUEST_SOURCE_KINDS_ALL,
            )
        } else {
            webview.AddWebResourceRequestedFilter(w!("*"), COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL)
        };
        if let Err(error) = filter {
            let _ = webview.remove_WebResourceRequested(request_token);
            return Err(error);
        }

        let permission_handler = PermissionRequestedEventHandler::create(Box::new(|_, args| {
            let Some(args) = args else { return Ok(()) };
            let mut kind = COREWEBVIEW2_PERMISSION_KIND::default();
            args.PermissionKind(&mut kind)?;
            if matches!(
                kind,
                COREWEBVIEW2_PERMISSION_KIND_MICROPHONE
                    | COREWEBVIEW2_PERMISSION_KIND_CAMERA
                    | COREWEBVIEW2_PERMISSION_KIND_NOTIFICATIONS
            ) {
                let uri = read_uri(|value| args.Uri(value))?;
                let allowed_origin =
                    Url::parse(&uri.to_string()).is_ok_and(|url| discord_origin(&url));
                if !allowed_origin {
                    args.SetState(COREWEBVIEW2_PERMISSION_STATE_DENY)?;
                }
                // Discord goes through WebView2's normal permission prompt.
            }
            Ok(())
        }));
        let mut permission_token = 0;
        webview.add_PermissionRequested(&permission_handler, &mut permission_token)?;

        if let Ok(capture) = webview.cast::<ICoreWebView2_27>() {
            let handler = ScreenCaptureStartingEventHandler::create(Box::new(|_, args| {
                let Some(args) = args else { return Ok(()) };
                let allowed = args
                    .OriginalSourceFrameInfo()
                    .and_then(|frame| read_uri(|value| frame.Source(value)))
                    .is_ok_and(|uri| {
                        Url::parse(&uri.to_string()).is_ok_and(|url| discord_origin(&url))
                    });
                if !allowed {
                    args.SetCancel(true)?;
                }
                // WebView2's native picker keeps screen, window and audio consent.
                Ok(())
            }));
            let mut token = 0;
            capture.add_ScreenCaptureStarting(&handler, &mut token)?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn filters_only_known_telemetry_routes_and_hosts() {
        for url in [
            "https://discord.com/api/v10/science",
            "https://ptb.discord.com/api/v9/metrics?value=1",
            "https://canary.discord.com/api/analytics/anything",
            "https://discord.com/track",
            "https://discord.com/api/v9/%73cience",
            "https://DISCORD.COM./api/v9/metrics",
            "https://o123.ingest.us.sentry.io/api/123/envelope/",
            "https://sentry.io",
            "https://sentry.discord.tools/api/991/store/",
        ] {
            assert!(is_telemetry_url(url), "{url}");
        }
        for url in [
            "https://discord.com/api/v9/messages?url=https://sentry.io",
            "https://discord.com/api/v9/channels/123/typing",
            "https://discord.com/api/v9/gateway",
            "https://discord.com/assets/metrics.js",
            "https://discord.com/api/v9/science-fiction",
            "https://discord.com/api/v/science",
            "https://notdiscord.com/api/v9/science",
            "https://discord.com.evil.example/api/v9/science",
            "https://discord.com@evil.example/api/v9/science",
            "https://sentry.io.evil.example/api/123/envelope/",
            "wss://gateway.discord.gg/?v=10",
        ] {
            assert!(!is_telemetry_url(url), "{url}");
        }
    }

    #[test]
    fn limits_media_permissions_to_secure_channel_origins() {
        for url in ["https://discord.com:443/app", "https://canary.discord.com"] {
            assert!(discord_origin(&Url::parse(url).expect("valid URL")));
        }
        for url in [
            "http://discord.com",
            "https://discord.com:8443",
            "https://discord.com.evil.example",
            "https://discord.com.",
            "https://user@discord.com",
        ] {
            assert!(!discord_origin(&Url::parse(url).expect("valid URL")));
        }
    }
}
