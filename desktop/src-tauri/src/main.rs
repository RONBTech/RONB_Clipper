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
    /// Where an update the server has downloaded waits for this app to put it in place.
    updates: PathBuf,
    /// Linux: the AppImage file that is running, which an update replaces. Mac: the app (RONB Clips.app) that is running.
    appimage: Option<PathBuf>,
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
        .env("RONBCLIPS_UPDATE_CHECK", "0") // the git-based check is for copies run from the source code
        .env("RONBCLIPS_APP_VERSION", env!("CARGO_PKG_VERSION")) // switches on "update available" in the page
        .env("RONBCLIPS_UPDATE_DIR", &server.updates)
        .env("PYTHONUNBUFFERED", "1")
        .env("PYTHONIOENCODING", "utf-8");
    let unset = |name: &str| std::env::var_os(name).is_none();
    if unset("RONBCLIPS_DATA") {
        cmd.env("RONBCLIPS_DATA", &data);
    }
    if let Some(file) = &server.appimage {
        cmd.env("RONBCLIPS_APP_FILE", file);
    } else if cfg!(target_os = "linux") && std::env::current_exe().map(|e| e.starts_with("/usr/")).unwrap_or(false) {
        cmd.env("RONBCLIPS_APP_DEB", "1"); // installed from the .deb: an update is installed by the system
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
    let mut builder = WebviewWindowBuilder::new(app, "main", start);
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone())?;
    }
    builder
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

/// The server has downloaded a new version and left a note (install.json). Put it in place and start again.
/// Linux: the new AppImage takes the old one's place (same name, so shortcuts keep working) and is opened.
/// Windows: the installer is run in passive mode; it replaces the app and opens it when it is done.
/// Mac: the downloaded disk image is opened, the new app is copied next to the old one and swapped in, and it is opened.
fn apply_update(app: &AppHandle, server: &Server) {
    let marker = server.updates.join("install.json");
    let Ok(text) = fs::read_to_string(&marker) else { return };
    let _ = fs::remove_file(&marker);
    let told = |why: &str| {
        let _ = fs::write(server.updates.join("install-error.json"), serde_json::json!({ "error": why }).to_string());
    };
    let note: serde_json::Value = serde_json::from_str(&text).unwrap_or_default();
    let name = note["file"].as_str().unwrap_or("");
    // Only a file the server put in the update folder: a plain name, nothing that climbs out of it.
    let plain = !name.is_empty() && !name.contains(['/', '\\']) && !name.contains("..");
    if !plain || !name.trim_start_matches('.').starts_with("ronbclips-update-") {
        return told("The update file was not what was expected, so it was not installed.");
    }
    let file = server.updates.join(name);
    if !file.is_file() {
        return told("The downloaded update is missing. Try again.");
    }
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::PermissionsExt;
        use std::os::unix::process::CommandExt;
        let Some(target) = server.appimage.clone() else {
            // Installed from the .deb: the system installs the new one (a password window), then the app opens again.
            if file.extension().map(|x| x != "deb").unwrap_or(true) {
                return told("This copy was not started from an AppImage.");
            }
            let quiet = |c: &mut Command| c.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).status();
            let done = quiet(Command::new("pkexec").args(["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y", "--allow-downgrades"]).arg(&file));
            match done {
                Ok(s) if s.success() => {}
                Ok(s) if matches!(s.code(), Some(126) | Some(127)) => return told("The update was not installed: the password window was closed or the password was refused. Try again."),
                _ => return told("The update could not be installed. Try again, or download the new .deb from the release page."),
            }
            let _ = fs::remove_file(&file);
            let mut cmd = Command::new("sh");
            cmd.args(["-c", "sleep 2; exec ronb-clips"]).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
            cmd.process_group(0); // not stopped together with this app
            stop_server(server);
            if let Err(e) = cmd.spawn() {
                return fail(app, &format!("The update was installed, but RONB Clips could not open again: {e}\n\nOpen it from the app menu yourself."));
            }
            return app.exit(0);
        };
        let _ = fs::set_permissions(&file, fs::Permissions::from_mode(0o755));
        if let Err(e) = fs::rename(&file, &target) {
            return told(&format!("The new version could not replace {}: {e}", target.display()));
        }
        // Everything the old AppImage set up for itself points into its own mount; the new one makes its own.
        let old = std::env::var("APPDIR").unwrap_or_default();
        let mut cmd = Command::new("sh");
        cmd.args(["-c", "sleep 2; exec \"$0\""]).arg(&target).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
        for (key, value) in std::env::vars() {
            if ["APPDIR", "APPIMAGE", "ARGV0", "OWD"].contains(&key.as_str()) {
                cmd.env_remove(&key);
            } else if !old.is_empty() && value.contains(&old) {
                let kept: Vec<&str> = value.split(':').filter(|part| !part.contains(&old)).collect();
                if kept.is_empty() { cmd.env_remove(&key); } else { cmd.env(&key, kept.join(":")); }
            }
        }
        cmd.process_group(0); // not stopped together with this app
        stop_server(server);
        if let Err(e) = cmd.spawn() {
            return fail(app, &format!("The update was installed, but RONB Clips could not open again: {e}\n\nOpen {} yourself.", target.display()));
        }
        app.exit(0);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        stop_server(server); // the installer replaces files the server holds open
        match Command::new(&file).args(["/P", "/R", "/UPDATE"]).creation_flags(0x0000_0008 | 0x0000_0200).spawn() {
            Ok(_) => app.exit(0),
            Err(e) => fail(app, &format!("The update could not be started: {e}\n\nIt is saved as {}. Open it yourself.", file.display())),
        }
    }
    #[cfg(target_os = "macos")]
    {
        use std::os::unix::process::CommandExt;
        let Some(target) = server.appimage.clone() else { return told("This copy was not started from the RONB Clips app.") };
        let Some(folder) = target.parent().map(Path::to_path_buf) else { return told("The app's folder could not be found.") };
        let mount = server.updates.join("ronbclips-update-mount");
        let _ = fs::remove_dir_all(&mount);
        if let Err(e) = fs::create_dir_all(&mount) {
            return told(&format!("The update could not be opened: {e}"));
        }
        let quiet = |c: &mut Command| c.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).status().map(|s| s.success()).unwrap_or(false);
        if !quiet(Command::new("hdiutil").args(["attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint"]).arg(&mount).arg(&file)) {
            let _ = fs::remove_dir_all(&mount);
            return told("The downloaded update could not be opened. Try again.");
        }
        let detach = |mount: &Path| {
            let _ = Command::new("hdiutil").args(["detach", "-force", "-quiet"]).arg(mount).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).status();
            let _ = fs::remove_dir(mount);
        };
        let new_app = fs::read_dir(&mount).ok().and_then(|d| d.flatten().map(|e| e.path()).find(|p| p.extension().map(|x| x == "app").unwrap_or(false)));
        let Some(new_app) = new_app else {
            detach(&mount);
            return told("The downloaded update did not contain the app.");
        };
        // Copy beside the old app first, so a failed copy leaves the old one untouched, then swap the two names.
        let staged = folder.join(".RONB Clips update.app");
        let old = folder.join(".RONB Clips old.app");
        let _ = fs::remove_dir_all(&staged);
        let _ = fs::remove_dir_all(&old);
        let copied = quiet(Command::new("ditto").arg(&new_app).arg(&staged));
        detach(&mount);
        if !copied {
            let _ = fs::remove_dir_all(&staged);
            return told("The new version could not be copied next to the old one. Check there is free space and that you may change the Applications folder.");
        }
        let _ = Command::new("xattr").args(["-dr", "com.apple.quarantine"]).arg(&staged).stdout(Stdio::null()).stderr(Stdio::null()).status();
        if let Err(e) = fs::rename(&target, &old) {
            let _ = fs::remove_dir_all(&staged);
            return told(&format!("The old version could not be put aside: {e}"));
        }
        if let Err(e) = fs::rename(&staged, &target) {
            let _ = fs::rename(&old, &target); // put the old one back
            return told(&format!("The new version could not take its place: {e}"));
        }
        let _ = fs::remove_dir_all(&old);
        let _ = fs::remove_file(&file);
        let mut cmd = Command::new("sh");
        cmd.args(["-c", "sleep 2; exec open -n \"$0\""]).arg(&target).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
        cmd.process_group(0); // not stopped together with this app
        stop_server(server);
        if let Err(e) = cmd.spawn() {
            return fail(app, &format!("The update was installed, but RONB Clips could not open again: {e}\n\nOpen it from Applications yourself."));
        }
        app.exit(0);
    }
    #[cfg(not(any(target_os = "linux", windows, target_os = "macos")))]
    {
        let _ = (app, &file);
        told("RONB Clips for this computer cannot install updates by itself yet.");
    }
}

fn fail(app: &AppHandle, text: &str) {
    app.dialog().message(text).title("RONB Clips").kind(MessageDialogKind::Error).blocking_show();
    app.exit(1);
}

/// The window could not be made at all, so nothing of ours can show a message: Windows itself is asked to.
fn no_window(why: &str) {
    #[cfg(windows)]
    {
        #[link(name = "user32")]
        extern "system" {
            fn MessageBoxW(owner: *mut std::ffi::c_void, text: *const u16, title: *const u16, kind: u32) -> i32;
        }
        let wide = |s: &str| s.encode_utf16().chain(Some(0)).collect::<Vec<u16>>();
        let text = wide(&format!(
            "RONB Clips could not open its window.\n\nIt needs Microsoft Edge WebView2, which is part of Windows 11. \
             Install or repair \"Microsoft Edge WebView2 Runtime\" from Microsoft's website, then open RONB Clips again.\n\n\
             Reason: {why}"
        ));
        let title = wide("RONB Clips");
        unsafe {
            MessageBoxW(std::ptr::null_mut(), text.as_ptr(), title.as_ptr(), 0x10); // 0x10: the error picture
        }
    }
    #[cfg(not(windows))]
    eprintln!("RONB Clips could not open its window: {why}");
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
    // From here on, watch that the server keeps running, and for an update that is ready to be put in place.
    loop {
        std::thread::sleep(Duration::from_millis(500));
        if server.quitting.load(Ordering::SeqCst) {
            return;
        }
        if server.updates.join("install.json").is_file() {
            apply_update(&app, &server);
            continue;
        }
        if let Some(how) = stopped(&server) {
            if !server.quitting.load(Ordering::SeqCst) {
                fail(&app, &format!("The RONB Clips server stopped ({how}).\n\nDetails are in {}", server.home.join("server.log").display()));
            }
            return;
        }
    }
}

/// An AppImage has no installer, so the desktop never learns its name or logo: the window and the taskbar show a
/// blank icon and the app is missing from the app menu. This writes a menu entry (and the logo) into the person's own
/// folders, pointing at wherever the AppImage is now. It is rewritten only when something changed, and if it cannot
/// be written the app simply carries on without it.
#[cfg(target_os = "linux")]
fn add_to_menu(data: &Path, appimage: &Path) {
    let quoted: String = appimage
        .to_string_lossy()
        .chars()
        .flat_map(|c| match c {
            '"' | '`' | '$' | '\\' => vec!['\\', c],
            '%' => vec!['%', '%'],
            _ => vec![c],
        })
        .collect();
    let entry = format!(
        "[Desktop Entry]\nType=Application\nName=RONB Clips\nComment=Turn long videos into captioned shorts\nExec=\"{quoted}\"\nIcon=ronb-clips\nTerminal=false\nCategories=AudioVideo;Video;\nStartupWMClass=ronb-clips\n"
    );
    let put = |path: PathBuf, bytes: &[u8]| {
        if fs::read(&path).map(|old| old == bytes).unwrap_or(false) {
            return;
        }
        if let Some(folder) = path.parent() {
            let _ = fs::create_dir_all(folder);
        }
        let _ = fs::write(&path, bytes);
    };
    put(data.join("icons/hicolor/512x512/apps/ronb-clips.png"), include_bytes!("../icons/icon.png"));
    put(data.join("applications/ronb-clips.desktop"), entry.as_bytes());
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
            // An AppImage is updated next to itself, so the new file can take its place in one step.
            #[cfg(not(target_os = "macos"))]
            let appimage = std::env::var_os("APPIMAGE").map(PathBuf::from).filter(|p| p.is_file());
            // On a Mac the same slot holds the app itself (.../RONB Clips.app), found from the running program.
            #[cfg(target_os = "macos")]
            let appimage = std::env::current_exe().ok().and_then(|exe| exe.ancestors().nth(3).map(Path::to_path_buf)).filter(|p| p.extension().map(|x| x == "app").unwrap_or(false));
            let updates = match appimage.as_ref().and_then(|p| p.parent()) {
                Some(folder) if cfg!(target_os = "linux") => folder.to_path_buf(),
                _ => home.join("updates"),
            };
            fs::create_dir_all(&updates)?;
            #[cfg(target_os = "linux")]
            if let (Some(file), Ok(data)) = (appimage.as_ref(), app.path().data_dir()) {
                add_to_menu(&data, file);
            }
            app.manage(Server {
                child: Mutex::new(None),
                quitting: AtomicBool::new(false),
                port: pick_port()?,
                token: new_secret(),
                home,
                updates,
                appimage,
            });
            // The window comes first: without one the server would start for nobody and be cut off half way.
            if let Err(e) = open_window(app.handle(), WebviewUrl::App("index.html".into())) {
                no_window(&e.to_string());
                std::process::exit(1);
            }
            let handle = app.handle().clone();
            std::thread::spawn(move || run(handle));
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
