// RONB Clips desktop app: starts the RONB Clips server on this computer, waits until it is ready, and shows it in a
// window of its own. The server only listens on this computer and only answers this window, which holds a secret.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::{self, File, OpenOptions};
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::webview::{DownloadEvent, NewWindowResponse};
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};
use tauri_plugin_opener::OpenerExt;

/// The video players shown inside the page. Everything else on the internet opens in the normal browser.
const PLAYERS: [&str; 3] = ["player.twitch.tv", "www.youtube-nocookie.com", "player.kick.com"];

struct Server {
    child: Mutex<Option<(Child, Option<ChildStdin>)>>,
    quitting: AtomicBool,
    port: u16,
    token: String,
    home: PathBuf,
}

/// The same place every time when it is free, so a sign-in address registered with YouTube keeps working.
fn pick_port() -> std::io::Result<u16> {
    for port in 8765..8770 {
        if TcpListener::bind(("127.0.0.1", port)).is_ok() {
            return Ok(port);
        }
    }
    Ok(TcpListener::bind(("127.0.0.1", 0))?.local_addr()?.port())
}

fn new_secret() -> String {
    let mut bytes = [0u8; 24];
    getrandom::fill(&mut bytes).expect("this computer could not make a random secret");
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// The server's log. The last one is kept as server.old.log once it grows past 5 MB.
fn open_log(home: &Path) -> Option<File> {
    let path = home.join("server.log");
    if fs::metadata(&path).map(|m| m.len() > 5_000_000).unwrap_or(false) {
        let _ = fs::rename(&path, home.join("server.old.log"));
    }
    OpenOptions::new().create(true).append(true).open(path).ok()
}

fn start_server(app: &AppHandle, server: &Server) -> std::io::Result<()> {
    let exe = if cfg!(windows) { "ronbclips-server.exe" } else { "ronbclips-server" };
    let inside = app.path().resource_dir().unwrap_or_default();
    let packed = inside.join("server").join(exe);
    let mut cmd = if packed.is_file() {
        let mut c = Command::new(&packed);
        c.current_dir(packed.parent().unwrap_or(&inside));
        c
    } else {
        // not packed: run the code in this repository (for working on RONB Clips)
        let python = std::env::var("RONBCLIPS_PYTHON").unwrap_or(if cfg!(windows) { "python" } else { "python3" }.into());
        let mut c = Command::new(python);
        c.args(["-m", "studio.server"]);
        c.current_dir(Path::new(env!("CARGO_MANIFEST_DIR")).join("../.."));
        c
    };
    let data = server.home.join("data");
    fs::create_dir_all(&data)?;
    cmd.env("RONBCLIPS_HOST", "127.0.0.1")
        .env("RONBCLIPS_PORT", server.port.to_string())
        .env("RONBCLIPS_DESKTOP_TOKEN", &server.token)
        .env("RONBCLIPS_PUBLIC_URL", format!("http://127.0.0.1:{}", server.port))
        .env("RONBCLIPS_STORAGE_FILE", server.home.join("storage.json"))
        .env("RONBCLIPS_UPDATE_CHECK", "0") // updates come as new installers
        .env("PYTHONUNBUFFERED", "1")
        .env("PYTHONIOENCODING", "utf-8");
    let unset = |name: &str| std::env::var_os(name).is_none();
    if unset("RONBCLIPS_DATA") {
        cmd.env("RONBCLIPS_DATA", &data);
    }
    let ffmpeg = inside.join("ffmpeg");
    if ffmpeg.is_dir() {
        cmd.env("RONBCLIPS_FFMPEG_DIR", ffmpeg);
    }
    // The speech model that comes inside the app: the one folder in "models". Choosing another one by hand wins.
    let models = inside.join("models");
    if unset("RONBCLIPS_MODELS") && unset("RONBCLIPS_ASR_MODEL") {
        if let Some(name) = fs::read_dir(&models).ok().and_then(|d| {
            d.flatten().find(|e| e.path().join("tokens.txt").is_file()).map(|e| e.file_name())
        }) {
            cmd.env("RONBCLIPS_MODELS", &models).env("RONBCLIPS_ASR_MODEL", name);
        }
    }
    for name in ["LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH"] {
        cmd.env_remove(name); // the Linux app sets these for itself; the server must not see them
    }
    cmd.stdin(Stdio::piped());
    match open_log(&server.home) {
        Some(log) => {
            cmd.stdout(Stdio::from(log.try_clone()?)).stderr(Stdio::from(log));
        }
        None => {
            cmd.stdout(Stdio::null()).stderr(Stdio::null());
        }
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // no black console window
    }
    let mut child = cmd.spawn()?;
    // The server closes by itself when this line to it is cut, even if the app crashes (see server_entry.py).
    let mut line = child.stdin.take();
    if let Some(pipe) = line.as_mut() {
        let _ = pipe.write_all(b"desktop\n");
    }
    *server.child.lock().unwrap() = Some((child, line));
    Ok(())
}

/// Has the server stopped by itself? Says how, if so.
fn stopped(server: &Server) -> Option<String> {
    match server.child.lock().unwrap().as_mut() {
        Some((child, _)) => child.try_wait().ok().flatten().map(|status| status.to_string()),
        None => Some("not running".into()),
    }
}

fn stop_server(server: &Server) {
    if server.quitting.swap(true, Ordering::SeqCst) {
        return;
    }
    let Some((mut child, line)) = server.child.lock().unwrap().take() else { return };
    drop(line); // asks it to close
    #[cfg(unix)]
    unsafe {
        libc::kill(child.id() as i32, libc::SIGTERM);
    }
    let until = Instant::now() + Duration::from_secs(5);
    while Instant::now() < until {
        if !matches!(child.try_wait(), Ok(None)) {
            return;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    let _ = child.kill();
    let _ = child.wait();
}

/// One small request to the server: (status, body). None when it did not answer.
fn get(port: u16, path: &str, token: &str) -> Option<(u16, String)> {
    let address = SocketAddr::from(([127, 0, 0, 1], port));
    let mut s = TcpStream::connect_timeout(&address, Duration::from_millis(500)).ok()?;
    s.set_read_timeout(Some(Duration::from_secs(3))).ok()?;
    write!(s, "GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nCookie: ronb_desktop={token}\r\nConnection: close\r\n\r\n").ok()?;
    let mut answer = String::new();
    s.take(100_000).read_to_string(&mut answer).ok()?;
    let status = answer.split_whitespace().nth(1)?.parse().ok()?;
    Some((status, answer.split_once("\r\n\r\n")?.1.to_string()))
}

fn say(app: &AppHandle, text: &str) {
    if let Some(win) = app.get_webview_window("main") {
        let text = serde_json::to_string(text).unwrap_or_default();
        let _ = win.eval(format!("document.getElementById('m').textContent = {text}"));
    }
}

/// Waits for the server, and for the speech model if it still has to be downloaded.
fn wait_until_ready(app: &AppHandle, server: &Server) -> Result<(), String> {
    let log = format!("\n\nDetails are in {}", server.home.join("server.log").display());
    let started = Instant::now();
    loop {
        if let Some(how) = stopped(server) {
            return Err(format!("The RONB Clips server stopped ({how}).{log}"));
        }
        if matches!(get(server.port, "/readyz", &server.token), Some((200, _))) {
            break;
        }
        if started.elapsed() > Duration::from_secs(120) {
            return Err(format!("The RONB Clips server did not answer in time.{log}"));
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    let mut failures = 0;
    loop {
        if let Some(how) = stopped(server) {
            return Err(format!("The RONB Clips server stopped ({how}).{log}"));
        }
        if let Some((200, body)) = get(server.port, "/api/setup", &server.token) {
            let s: serde_json::Value = serde_json::from_str(&body).unwrap_or_default();
            if s["ready"] == true {
                return Ok(());
            }
            let error = s["error"].as_str().unwrap_or("");
            if !error.is_empty() {
                failures += 1;
                if failures > 3 {
                    return Err(format!(
                        "The one-time download of the speech model failed. Check the internet connection and free disk \
                         space, then open RONB Clips again.\n\nReason: {error}"
                    ));
                }
            }
            if s["doing"] == true {
                say(app, &format!("Getting the speech model (one time): {}%", s["percent"]));
            }
        }
        std::thread::sleep(Duration::from_secs(1));
    }
}

/// A name in the Downloads folder that is not taken yet: "clip.mp4", then "clip (2).mp4".
fn download_to(folder: &Path, name: &str) -> PathBuf {
    let path = folder.join(name);
    if !path.exists() {
        return path;
    }
    let p = Path::new(name);
    let stem = p.file_stem().unwrap_or_default().to_string_lossy().into_owned();
    let ext = p.extension().map(|e| format!(".{}", e.to_string_lossy())).unwrap_or_default();
    (2..).map(|n| folder.join(format!("{stem} ({n}){ext}"))).find(|p| !p.exists()).unwrap_or(path)
}

fn open_window(app: &AppHandle, start: WebviewUrl) -> tauri::Result<()> {
    let port = app.state::<Server>().port;
    let for_links = app.clone();
    let for_windows = app.clone();
    WebviewWindowBuilder::new(app, "main", start)
        .title("RONB Clips")
        .inner_size(1360.0, 860.0)
        .min_inner_size(420.0, 600.0)
        .center()
        .disable_drag_drop_handler() // so dropping a video onto the page works
        .enable_clipboard_access()
        .on_navigation(move |url| {
            let host = url.host_str().unwrap_or("");
            let own = match url.scheme() {
                "tauri" | "about" | "blob" | "data" => true,
                "http" | "https" => {
                    host == "tauri.localhost"
                        || (host == "127.0.0.1" && url.port() == Some(port))
                        || (url.scheme() == "https" && PLAYERS.contains(&host))
                }
                _ => false,
            };
            if !own && matches!(url.scheme(), "http" | "https") {
                let _ = for_links.opener().open_url(url.as_str(), None::<&str>);
            }
            own
        })
        .on_new_window(move |url, _| {
            if matches!(url.scheme(), "http" | "https") {
                let _ = for_windows.opener().open_url(url.as_str(), None::<&str>);
            }
            NewWindowResponse::Deny
        })
        .on_download(|webview, event| {
            match event {
                DownloadEvent::Requested { url, destination } => {
                    let name = destination
                        .file_name()
                        .map(|n| n.to_string_lossy().into_owned())
                        .or_else(|| url.path_segments().and_then(|mut s| s.next_back()).map(str::to_string))
                        .filter(|n| !n.is_empty())
                        .unwrap_or_else(|| "clip.mp4".into());
                    if let Ok(folder) = webview.path().download_dir() {
                        *destination = download_to(&folder, &name);
                    }
                }
                DownloadEvent::Finished { path, success, .. } => {
                    if success {
                        let shown = path.or_else(|| webview.path().download_dir().ok());
                        if let Some(p) = shown {
                            let _ = if p.is_dir() {
                                webview.opener().open_path(p.to_string_lossy(), None::<&str>)
                            } else {
                                webview.opener().reveal_item_in_dir(p)
                            };
                        }
                    }
                }
                _ => {}
            }
            true
        })
        .build()?;
    Ok(())
}

fn fail(app: &AppHandle, text: &str) {
    app.dialog().message(text).title("RONB Clips").kind(MessageDialogKind::Error).blocking_show();
    app.exit(1);
}

/// The page that hands this window its secret and then shows RONB Clips.
fn front_door(server: &Server) -> Url {
    format!("http://127.0.0.1:{}/desktop/open?key={}", server.port, server.token).parse().expect("a plain address")
}

fn run(app: AppHandle) {
    let server = app.state::<Server>();
    if let Err(e) = start_server(&app, &server) {
        return fail(&app, &format!("RONB Clips could not start: {e}"));
    }
    if let Err(text) = wait_until_ready(&app, &server) {
        if !server.quitting.load(Ordering::SeqCst) {
            fail(&app, &text);
        }
        return;
    }
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.navigate(front_door(&server));
    }
    // From here on, only watch that the server keeps running.
    loop {
        std::thread::sleep(Duration::from_secs(2));
        if server.quitting.load(Ordering::SeqCst) {
            return;
        }
        if let Some(how) = stopped(&server) {
            if !server.quitting.load(Ordering::SeqCst) {
                fail(&app, &format!("The RONB Clips server stopped ({how}).\n\nDetails are in {}", server.home.join("server.log").display()));
            }
            return;
        }
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(win) = app.get_webview_window("main") {
                let _ = win.unminimize();
                let _ = win.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            let home = app.path().config_dir()?.join("RONB Clips"); // where earlier versions kept everything
            fs::create_dir_all(&home)?;
            app.manage(Server {
                child: Mutex::new(None),
                quitting: AtomicBool::new(false),
                port: pick_port()?,
                token: new_secret(),
                home,
            });
            let handle = app.handle().clone();
            std::thread::spawn(move || run(handle));
            open_window(app.handle(), WebviewUrl::App("index.html".into()))?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("RONB Clips could not open its window")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                if let Some(server) = app.try_state::<Server>() {
                    stop_server(&server);
                }
            }
        });
}
