use std::{
    error::Error,
    io,
    os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle},
    ptr::{null, null_mut},
    sync::{Arc, Mutex},
    thread,
    time::{Duration, Instant},
};

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tauri::AppHandle;
use windows_sys::Win32::{
    Foundation::{
        LocalFree, ERROR_IO_PENDING, ERROR_PIPE_CONNECTED, HANDLE, INVALID_HANDLE_VALUE,
        WAIT_OBJECT_0, WAIT_TIMEOUT,
    },
    Security::{
        Authorization::{
            ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW,
            SDDL_REVISION_1,
        },
        GetTokenInformation, TokenUser, SECURITY_ATTRIBUTES, TOKEN_QUERY, TOKEN_USER,
    },
    Storage::FileSystem::{
        ReadFile, WriteFile, FILE_FLAG_FIRST_PIPE_INSTANCE, FILE_FLAG_OVERLAPPED,
        PIPE_ACCESS_DUPLEX,
    },
    System::{
        Pipes::{
            ConnectNamedPipe, CreateNamedPipeW, DisconnectNamedPipe, PIPE_REJECT_REMOTE_CLIENTS,
        },
        Threading::{
            CreateEventW, GetCurrentProcess, OpenProcessToken, SetEvent, WaitForMultipleObjects,
            WaitForSingleObject, INFINITE,
        },
        IO::{CancelIoEx, GetOverlappedResult, OVERLAPPED},
    },
};

use crate::dispatch;

const HANDSHAKE: u32 = 0;
const FRAME: u32 = 1;
const PING: u32 = 3;
const PONG: u32 = 4;
const MAX_PAYLOAD: usize = 16 * 1024;
const FRAME_TIMEOUT: Duration = Duration::from_secs(5);

static SERVER_STOP: Mutex<Option<Arc<OwnedHandle>>> = Mutex::new(None);
static DELIVERY: Mutex<Delivery> = Mutex::new(Delivery {
    latest: Value::Null,
    pending: false,
});

struct Delivery {
    latest: Value,
    pending: bool,
}

pub fn start(app: &AppHandle) -> Result<(), Box<dyn Error>> {
    let mut slot = SERVER_STOP
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    if slot.is_some() {
        return Ok(());
    }

    let pipe = create_pipe(r"\\.\pipe\discord-ipc-0")?;
    let stop = Arc::new(event()?);
    let worker_stop = Arc::clone(&stop);
    let app = app.clone();
    thread::Builder::new()
        .name("denyed-rpc".into())
        .spawn(move || serve(&app, &pipe, &worker_stop))?;
    *slot = Some(stop);
    Ok(())
}

pub fn stop() {
    if let Some(event) = SERVER_STOP
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
        .take()
    {
        unsafe { SetEvent(event.as_raw_handle()) };
    }
}

#[derive(Deserialize)]
struct Handshake {
    v: u32,
    client_id: String,
}

#[derive(Deserialize)]
struct Request {
    cmd: String,
    nonce: String,
    args: SetActivity,
}

#[derive(Deserialize)]
struct SetActivity {
    pid: u32,
    activity: Value,
}

#[derive(Deserialize, Serialize)]
struct Activity {
    #[serde(default, rename = "type")]
    kind: u8,
    #[serde(skip_serializing_if = "Option::is_none")]
    name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    details: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    state: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    timestamps: Option<Timestamps>,
    #[serde(skip_serializing_if = "Option::is_none")]
    assets: Option<Assets>,
    #[serde(skip_serializing_if = "Option::is_none")]
    instance: Option<bool>,
}

#[derive(Deserialize, Serialize)]
struct Timestamps {
    #[serde(skip_serializing_if = "Option::is_none")]
    start: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    end: Option<u64>,
}

#[derive(Deserialize, Serialize)]
struct Assets {
    #[serde(skip_serializing_if = "Option::is_none")]
    large_image: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    large_text: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    small_image: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    small_text: Option<String>,
}

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "Message Rich Presence invalide")
}

fn application_id(payload: &[u8]) -> io::Result<String> {
    let request: Handshake = serde_json::from_slice(payload).map_err(|_| invalid())?;
    if request.v != 1
        || !(17..=20).contains(&request.client_id.len())
        || request.client_id.starts_with('0')
        || !request.client_id.bytes().all(|byte| byte.is_ascii_digit())
        || !request.client_id.parse::<u64>().is_ok_and(|id| id > 0)
    {
        return Err(invalid());
    }
    Ok(request.client_id)
}

fn activity_update(payload: &[u8], app_id: &str) -> io::Result<(String, Value)> {
    let request: Request = serde_json::from_slice(payload).map_err(|_| invalid())?;
    if request.cmd != "SET_ACTIVITY" || request.args.pid == 0 || !text(&request.nonce) {
        return Err(invalid());
    }
    if request.args.activity.is_null() {
        return Ok((request.nonce, Value::Null));
    }

    let mut activity: Activity =
        serde_json::from_value(request.args.activity).map_err(|_| invalid())?;
    if let Some(times) = &mut activity.timestamps {
        times.start = times.start.map(web_timestamp);
        times.end = times.end.map(web_timestamp);
    }
    if !matches!(activity.kind, 0 | 2 | 3 | 5)
        || ![&activity.name, &activity.details, &activity.state]
            .into_iter()
            .flatten()
            .all(|value| text(value))
        || activity.timestamps.as_ref().is_some_and(|times| {
            let valid = |time| (1..=253_402_300_799_999_u64).contains(&time);
            !times.start.is_none_or(valid)
                || !times.end.is_none_or(valid)
                || matches!((times.start, times.end), (Some(start), Some(end)) if end < start)
        })
        || activity.assets.as_ref().is_some_and(|assets| {
            ![&assets.large_image, &assets.small_image]
                .into_iter()
                .flatten()
                .all(|key| asset_key(key))
                || ![&assets.large_text, &assets.small_text]
                    .into_iter()
                    .flatten()
                    .all(|value| text(value))
        })
    {
        return Err(invalid());
    }

    // Only the typed activity fields above cross the bridge. URLs and interaction metadata
    // such as buttons, party payloads and join secrets are discarded by deserialization.
    let Value::Object(mut sanitized) = serde_json::to_value(activity)? else {
        return Err(invalid());
    };
    sanitized.insert("application_id".into(), Value::String(app_id.into()));
    Ok((request.nonce, Value::Object(sanitized)))
}

fn text(value: &str) -> bool {
    !value.is_empty() && value.chars().count() <= 128 && !value.chars().any(char::is_control)
}

fn web_timestamp(time: u64) -> u64 {
    // Legacy discord-rpc clients send epoch seconds. Newer clients may use milliseconds.
    if time < 100_000_000_000 {
        time * 1000
    } else {
        time
    }
}

fn asset_key(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 128
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'_' | b'-'))
}

fn serve(app: &AppHandle, pipe: &OwnedHandle, stop: &OwnedHandle) {
    let connection = Connection { pipe, stop };
    loop {
        if connection.connect().is_err() {
            return;
        }
        let mut published = false;
        let result = connection.session(app, &mut published);
        if published {
            publish(app, Value::Null);
        }
        unsafe { DisconnectNamedPipe(pipe.as_raw_handle()) };
        if result.is_err_and(|error| error.kind() == io::ErrorKind::Interrupted) {
            return;
        }
    }
}

fn publish(app: &AppHandle, activity: Value) {
    {
        let mut delivery = DELIVERY
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        if delivery.latest == activity {
            return;
        }
        delivery.latest = activity;
        if std::mem::replace(&mut delivery.pending, true) {
            return;
        }
    }

    let handle = app.clone();
    if app
        .run_on_main_thread(move || {
            let activity = {
                let mut delivery = DELIVERY
                    .lock()
                    .unwrap_or_else(std::sync::PoisonError::into_inner);
                delivery.pending = false;
                delivery.latest.clone()
            };
            let _ = dispatch(&handle, "denyed://activity", &activity);
        })
        .is_err()
    {
        DELIVERY
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .pending = false;
    }
}

pub fn replay(app: &AppHandle) {
    let activity = DELIVERY
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
        .latest
        .clone();
    if !activity.is_null() {
        let _ = dispatch(app, "denyed://activity", &activity);
    }
}

struct LocalAllocation(*mut std::ffi::c_void);

impl Drop for LocalAllocation {
    fn drop(&mut self) {
        unsafe { LocalFree(self.0) };
    }
}

fn create_pipe(name: &str) -> io::Result<OwnedHandle> {
    let mut token = null_mut();
    if unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token) } == 0 {
        return Err(io::Error::last_os_error());
    }
    let token = own(token)?;
    let mut bytes = 0;
    unsafe { GetTokenInformation(token.as_raw_handle(), TokenUser, null_mut(), 0, &mut bytes) };
    if (bytes as usize) < std::mem::size_of::<TOKEN_USER>() {
        return Err(io::Error::last_os_error());
    }
    // A word-aligned buffer keeps the leading TOKEN_USER and its SID pointer aligned.
    let mut data = vec![0_usize; (bytes as usize).div_ceil(std::mem::size_of::<usize>())];
    if unsafe {
        GetTokenInformation(
            token.as_raw_handle(),
            TokenUser,
            data.as_mut_ptr().cast(),
            bytes,
            &mut bytes,
        )
    } == 0
    {
        return Err(io::Error::last_os_error());
    }
    let user = unsafe { &*data.as_ptr().cast::<TOKEN_USER>() };
    let mut sid = null_mut();
    if unsafe { ConvertSidToStringSidW(user.User.Sid, &mut sid) } == 0 {
        return Err(io::Error::last_os_error());
    }
    let _sid_allocation = LocalAllocation(sid.cast());
    let sid = unsafe {
        let len = (0..).take_while(|index| *sid.add(*index) != 0).count();
        std::slice::from_raw_parts(sid, len)
    };

    let sddl: Vec<u16> = "D:P(A;;GRGW;;;"
        .encode_utf16()
        .chain(sid.iter().copied())
        .chain(")\0".encode_utf16())
        .collect();
    let mut descriptor = null_mut();
    if unsafe {
        ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl.as_ptr(),
            SDDL_REVISION_1,
            &mut descriptor,
            null_mut(),
        )
    } == 0
    {
        return Err(io::Error::last_os_error());
    }
    let _descriptor_allocation = LocalAllocation(descriptor);
    let attributes = SECURITY_ATTRIBUTES {
        nLength: std::mem::size_of::<SECURITY_ATTRIBUTES>() as u32,
        lpSecurityDescriptor: descriptor,
        bInheritHandle: 0,
    };
    let name: Vec<u16> = name.encode_utf16().chain([0]).collect();
    // Never join an existing server's instances if another Discord client owns this name.
    own(unsafe {
        CreateNamedPipeW(
            name.as_ptr(),
            PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
            PIPE_REJECT_REMOTE_CLIENTS,
            1,
            MAX_PAYLOAD as u32,
            MAX_PAYLOAD as u32,
            0,
            &attributes,
        )
    })
}

fn own(handle: HANDLE) -> io::Result<OwnedHandle> {
    if handle.is_null() || handle == INVALID_HANDLE_VALUE {
        return Err(io::Error::last_os_error());
    }
    Ok(unsafe { OwnedHandle::from_raw_handle(handle) })
}

fn event() -> io::Result<OwnedHandle> {
    own(unsafe { CreateEventW(null(), 1, 0, null()) })
}

struct Connection<'a> {
    pipe: &'a OwnedHandle,
    stop: &'a OwnedHandle,
}

impl Connection<'_> {
    fn connect(&self) -> io::Result<()> {
        match self.overlapped(None, |pipe, operation| unsafe {
            ConnectNamedPipe(pipe, operation)
        }) {
            Ok(_) => Ok(()),
            Err(error) if error.raw_os_error() == Some(ERROR_PIPE_CONNECTED as i32) => Ok(()),
            Err(error) => Err(error),
        }
    }

    fn session(&self, app: &AppHandle, published: &mut bool) -> io::Result<()> {
        let hello = self.read_frame(Some(Instant::now() + FRAME_TIMEOUT))?;
        if hello.0 != HANDSHAKE {
            return Err(invalid());
        }
        let app_id = application_id(&hello.1)?;
        self.write_json(json!({
            "cmd": "DISPATCH",
            "evt": "READY",
            "data": {
                "v": 1,
                "config": {},
                "user": { "id": "0", "username": "DENYED", "discriminator": "0000", "avatar": null }
            }
        }))?;

        loop {
            let (opcode, payload) = self.read_frame(None)?;
            match opcode {
                FRAME => {
                    let (nonce, activity) = activity_update(&payload, &app_id)?;
                    *published = !activity.is_null();
                    publish(app, activity);
                    self.write_json(
                        json!({ "cmd": "SET_ACTIVITY", "nonce": nonce, "data": null }),
                    )?;
                }
                PING => self.write_frame(PONG, &payload)?,
                _ => return Err(invalid()),
            }
        }
    }

    fn read_frame(&self, deadline: Option<Instant>) -> io::Result<(u32, Vec<u8>)> {
        let mut header = [0; 8];
        self.read_exact(&mut header[..1], deadline)?;
        let frame_deadline = deadline.unwrap_or_else(|| Instant::now() + FRAME_TIMEOUT);
        self.read_exact(&mut header[1..], Some(frame_deadline))?;
        let [a, b, c, d, e, f, g, h] = header;
        let opcode = u32::from_le_bytes([a, b, c, d]);
        let length = u32::from_le_bytes([e, f, g, h]) as usize;
        if length > MAX_PAYLOAD {
            return Err(invalid());
        }
        let mut payload = vec![0; length];
        self.read_exact(&mut payload, Some(frame_deadline))?;
        Ok((opcode, payload))
    }

    fn read_exact(&self, mut data: &mut [u8], deadline: Option<Instant>) -> io::Result<()> {
        while !data.is_empty() {
            let count = self.overlapped(deadline, |pipe, operation| unsafe {
                ReadFile(
                    pipe,
                    data.as_mut_ptr(),
                    data.len() as u32,
                    null_mut(),
                    operation,
                )
            })?;
            if count == 0 {
                return Err(io::Error::from(io::ErrorKind::UnexpectedEof));
            }
            data = &mut data[count..];
        }
        Ok(())
    }

    fn write_json(&self, payload: Value) -> io::Result<()> {
        self.write_frame(FRAME, &serde_json::to_vec(&payload)?)
    }

    fn write_frame(&self, opcode: u32, payload: &[u8]) -> io::Result<()> {
        let deadline = Instant::now() + FRAME_TIMEOUT;
        let mut frame = Vec::with_capacity(8 + payload.len());
        frame.extend(opcode.to_le_bytes());
        frame.extend((payload.len() as u32).to_le_bytes());
        frame.extend(payload);
        let mut remaining = frame.as_slice();
        while !remaining.is_empty() {
            let count = self.overlapped(Some(deadline), |pipe, operation| unsafe {
                WriteFile(
                    pipe,
                    remaining.as_ptr(),
                    remaining.len() as u32,
                    null_mut(),
                    operation,
                )
            })?;
            if count == 0 {
                return Err(io::Error::from(io::ErrorKind::WriteZero));
            }
            remaining = &remaining[count..];
        }
        Ok(())
    }

    fn overlapped(
        &self,
        deadline: Option<Instant>,
        begin: impl FnOnce(HANDLE, *mut OVERLAPPED) -> i32,
    ) -> io::Result<usize> {
        if unsafe { WaitForSingleObject(self.stop.as_raw_handle(), 0) } == WAIT_OBJECT_0 {
            return Err(io::Error::from(io::ErrorKind::Interrupted));
        }
        if deadline.is_some_and(|deadline| deadline <= Instant::now()) {
            return Err(io::Error::from(io::ErrorKind::TimedOut));
        }
        let pipe = self.pipe.as_raw_handle();
        let event = event()?;
        let mut operation = OVERLAPPED {
            hEvent: event.as_raw_handle(),
            ..OVERLAPPED::default()
        };
        let mut transferred = 0;
        if begin(pipe, &mut operation) != 0 {
            if unsafe { GetOverlappedResult(pipe, &operation, &mut transferred, 0) } == 0 {
                return Err(io::Error::last_os_error());
            }
            return Ok(transferred as usize);
        }
        let error = io::Error::last_os_error();
        if error.raw_os_error() != Some(ERROR_IO_PENDING as i32) {
            return Err(error);
        }

        let handles = [self.stop.as_raw_handle(), event.as_raw_handle()];
        let timeout = deadline.map_or(INFINITE, |deadline| {
            deadline
                .saturating_duration_since(Instant::now())
                .as_millis() as u32
        });
        let result = unsafe { WaitForMultipleObjects(2, handles.as_ptr(), 0, timeout) };
        if result == WAIT_OBJECT_0 + 1 {
            if unsafe { GetOverlappedResult(pipe, &operation, &mut transferred, 0) } == 0 {
                return Err(io::Error::last_os_error());
            }
            return Ok(transferred as usize);
        }

        let error = match result {
            WAIT_OBJECT_0 => io::Error::from(io::ErrorKind::Interrupted),
            WAIT_TIMEOUT => io::Error::from(io::ErrorKind::TimedOut),
            _ => io::Error::last_os_error(),
        };
        // Keep the buffer, event and OVERLAPPED alive until cancellation has completed.
        unsafe {
            CancelIoEx(pipe, &operation);
            GetOverlappedResult(pipe, &operation, &mut transferred, 1);
        }
        Err(error)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        fs::OpenOptions,
        io::{Read, Write},
    };

    #[test]
    fn named_pipe_reads_fragmented_frames_and_cancels_pending_read() {
        let name = format!(r"\\.\pipe\denyed-rpc-test-{}", std::process::id());
        let pipe = create_pipe(&name).expect("create isolated pipe for this test");
        let stop = Arc::new(event().expect("create stop event"));
        let worker_stop = Arc::clone(&stop);
        let server = thread::spawn(move || {
            let connection = Connection {
                pipe: &pipe,
                stop: &worker_stop,
            };
            connection.connect().expect("connect test server");
            let (opcode, payload) = connection
                .read_frame(Some(Instant::now() + FRAME_TIMEOUT))
                .expect("read test frame");
            assert_eq!(opcode, PING);
            assert_eq!(payload, b"test");
            connection
                .write_frame(PONG, &payload)
                .expect("write test response");
            assert_eq!(
                connection
                    .read_frame(None)
                    .expect_err("stop cancels read")
                    .kind(),
                io::ErrorKind::Interrupted,
            );
        });

        let mut client = OpenOptions::new()
            .read(true)
            .write(true)
            .open(name)
            .expect("open test client");
        client.write_all(&PING.to_le_bytes()).expect("write opcode");
        client
            .write_all(&4_u32.to_le_bytes())
            .expect("write length");
        client.write_all(b"test").expect("write payload");
        let mut response = [0; 12];
        client
            .read_exact(&mut response)
            .expect("receive test response");
        assert_eq!(&response[..4], &PONG.to_le_bytes());
        assert_eq!(&response[8..], b"test");
        assert_ne!(unsafe { SetEvent(stop.as_raw_handle()) }, 0);
        server.join().expect("test server exits");
    }

    #[test]
    fn handshake_requires_version_one_and_decimal_client_id() {
        assert_eq!(
            application_id(br#"{"v":1,"client_id":"123456789012345678"}"#)
                .expect("valid handshake"),
            "123456789012345678"
        );
        assert!(application_id(br#"{"v":2,"client_id":"123456789012345678"}"#).is_err());
        assert!(application_id(br#"{"v":1,"client_id":"../12"}"#).is_err());
    }

    #[test]
    fn only_validated_activity_fields_cross_the_bridge() {
        let (_, activity) = activity_update(
            br#"{"cmd":"SET_ACTIVITY","nonce":"1","args":{"pid":42,"activity":{"details":"Playing","application_id":"999","buttons":[{"url":"https://external.test"}],"secrets":{"join":"private"}}}}"#,
            "123",
        )
        .expect("valid activity");
        assert_eq!(
            activity,
            json!({ "application_id": "123", "type": 0, "details": "Playing" })
        );
        assert!(activity_update(
            br#"{"cmd":"AUTHORIZE","nonce":"1","args":{"pid":42,"activity":null}}"#,
            "123"
        )
        .is_err());
    }

    #[test]
    fn validates_assets_and_accepts_explicit_clear() {
        assert!(activity_update(
            br#"{"cmd":"SET_ACTIVITY","nonce":"1","args":{"pid":42,"activity":{"assets":{"large_image":"https://external.test/img"}}}}"#,
            "123",
        )
        .is_err());
        let (_, activity) = activity_update(
            br#"{"cmd":"SET_ACTIVITY","nonce":"1","args":{"pid":42,"activity":null}}"#,
            "123",
        )
        .expect("clear activity");
        assert!(activity.is_null());
    }

    #[test]
    fn normalizes_legacy_second_timestamps_for_the_web_activity() {
        let (_, activity) = activity_update(
            br#"{"cmd":"SET_ACTIVITY","nonce":"1","args":{"pid":42,"activity":{"timestamps":{"start":1700000000,"end":1700000060000}}}}"#,
            "123456789012345678",
        )
        .expect("valid activity");
        assert_eq!(
            activity["timestamps"],
            json!({ "start": 1_700_000_000_000_u64, "end": 1_700_000_060_000_u64 })
        );
    }
}
