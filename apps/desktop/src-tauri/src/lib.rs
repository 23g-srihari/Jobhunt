use std::fs::OpenOptions;
use std::io::Write;
use std::process::{Child, Command};
use std::sync::{Arc, Mutex};
use tauri::Manager;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

fn log(msg: &str) {
    let log_dir = if let Ok(local_app_data) = std::env::var("LOCALAPPDATA") {
        std::path::PathBuf::from(local_app_data)
            .join("JobHunt")
            .join("logs")
    } else {
        std::path::PathBuf::from("logs")
    };
    let _ = std::fs::create_dir_all(&log_dir);
    let log_file = log_dir.join("desktop.log");
    if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(log_file) {
        let _ = writeln!(f, "[DEBUG] {}", msg);
    }
}

fn find_backend_binary(app: &tauri::App) -> Option<std::path::PathBuf> {
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let p1 = dir.join("jobhunt-api-x86_64-pc-windows-msvc.exe");
            if p1.exists() {
                log(&format!("Found backend binary at {:?}", p1));
                return Some(p1);
            }
            let p2 = dir.join("jobhunt-api.exe");
            if p2.exists() {
                log(&format!("Found backend binary at {:?}", p2));
                return Some(p2);
            }
        }
    }

    if let Ok(res_dir) = app.path().resource_dir() {
        let p1 = res_dir.join("jobhunt-api-x86_64-pc-windows-msvc.exe");
        if p1.exists() {
            log(&format!("Found backend binary in resource_dir at {:?}", p1));
            return Some(p1);
        }
        let p2 = res_dir.join("jobhunt-api.exe");
        if p2.exists() {
            log(&format!("Found backend binary in resource_dir at {:?}", p2));
            return Some(p2);
        }
    }

    let dev_bin =
        std::path::PathBuf::from("src-tauri/binaries/jobhunt-api-x86_64-pc-windows-msvc.exe");
    if dev_bin.exists() {
        log(&format!("Found backend binary in dev_bin at {:?}", dev_bin));
        return Some(dev_bin);
    }

    log("Backend binary NOT found in any expected location");
    None
}

fn spawn_backend(app: &tauri::App) -> Option<Child> {
    let bin = find_backend_binary(app)?;
    let mut cmd = Command::new(&bin);

    if let Some(parent) = bin.parent() {
        cmd.current_dir(parent);
    }

    #[cfg(windows)]
    {
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    match cmd.spawn() {
        Ok(child) => {
            log(&format!(
                "Successfully spawned backend with pid {}",
                child.id()
            ));
            Some(child)
        }
        Err(e) => {
            log(&format!("Failed to spawn backend: {:?}", e));
            None
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    log("Starting JobHunt desktop app...");
    let backend_state = Arc::new(Mutex::new(None));
    let cleanup_backend = backend_state.clone();

    tauri::Builder::default()
        .setup(move |app| {
            log("Inside tauri setup hook");
            let child = spawn_backend(app);
            *backend_state.lock().unwrap() = child;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(move |_app_handle, event| match &event {
            tauri::RunEvent::ExitRequested { code, .. } => {
                log(&format!(
                    "ExitRequested event received with code {:?}",
                    code
                ));
                if let Ok(mut lock) = cleanup_backend.lock() {
                    if let Some(mut child) = lock.take() {
                        log("Terminating backend child process");
                        let _ = child.kill();
                    }
                }
            }
            tauri::RunEvent::Exit => {
                log("Exit event received");
                if let Ok(mut lock) = cleanup_backend.lock() {
                    if let Some(mut child) = lock.take() {
                        log("Terminating backend child process on Exit");
                        let _ = child.kill();
                    }
                }
            }
            _ => {}
        });
}
