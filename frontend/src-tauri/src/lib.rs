#![allow(clippy::too_many_arguments)]

// ── Generated gRPC stubs ──────────────────────────────────────────────────────
//
// Module hierarchy must mirror the proto package hierarchy exactly.
// Generated code for `videoanalyst.video.v1` uses `super::super::common::v1::...`
// which means:  super = video,  super::super = videoanalyst  → must find common there.
pub mod videoanalyst {
    pub mod common {
        pub mod v1 {
            tonic::include_proto!("videoanalyst.common.v1");
        }
    }
    pub mod video {
        pub mod v1 {
            tonic::include_proto!("videoanalyst.video.v1");
        }
    }
    pub mod chat {
        pub mod v1 {
            tonic::include_proto!("videoanalyst.chat.v1");
        }
    }
}

mod commands;

use std::sync::Mutex;
use tauri::{Manager, RunEvent};
use tauri_plugin_shell::process::CommandChild;
use tonic::transport::Channel;

use videoanalyst::chat::v1::chat_service_client::ChatServiceClient;
use videoanalyst::video::v1::video_service_client::VideoServiceClient;

// ── Shared state ──────────────────────────────────────────────────────────────

/// Cheap-to-clone tonic clients — each command handler calls `.clone()` per request.
pub(crate) struct GrpcClients {
    pub video: VideoServiceClient<Channel>,
    pub chat: ChatServiceClient<Channel>,
}

/// Holds the sidecar process handle so we can kill it on app exit.
struct BackendHandle(Mutex<Option<CommandChild>>);

// ── Helpers used by commands module ──────────────────────────────────────────

pub(crate) fn ts_to_iso(ts: &prost_types::Timestamp) -> String {
    chrono::DateTime::from_timestamp(ts.seconds, ts.nanos as u32)
        .unwrap_or_default()
        .to_rfc3339_opts(chrono::SecondsFormat::Millis, true)
}

pub(crate) fn ts_opt(opt: Option<&prost_types::Timestamp>) -> serde_json::Value {
    opt.map(|t| serde_json::Value::String(ts_to_iso(t)))
        .unwrap_or(serde_json::Value::Null)
}

pub(crate) fn analysis_status_str(code: i32) -> &'static str {
    match code {
        1 => "pending",
        2 => "in_progress",
        3 | 5 => "completed",
        4 => "failed",
        _ => "unknown",
    }
}

pub(crate) fn agent_kind_str(code: i32) -> &'static str {
    match code {
        1 => "orchestrator",
        2 => "transcription",
        3 => "vision",
        4 => "report",
        _ => "unknown",
    }
}

// ── App entry point ───────────────────────────────────────────────────────────

pub fn run() {
    // Lazy channel: connects on the first RPC call, not at startup.
    //
    // `connect_lazy()` builds a hyper connection pool that must be created from
    // inside a Tokio runtime context. `tauri::async_runtime` is Tauri's global
    // Tokio runtime (the same one command handlers run on), so we enter it here.
    let channel = tauri::async_runtime::block_on(async {
        Channel::from_static("http://127.0.0.1:50051").connect_lazy()
    });

    let clients = GrpcClients {
        video: VideoServiceClient::new(channel.clone()),
        chat: ChatServiceClient::new(channel),
    };

    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(clients)
        .manage(BackendHandle(Mutex::new(None)))
        .setup(|app| {
            // Only spawn the packaged backend in release builds.
            // In dev (`npm run dev` / `cargo tauri dev`) start Python separately.
            #[cfg(not(debug_assertions))]
            {
                use tauri_plugin_shell::ShellExt;
                let (rx, child) = app
                    .shell()
                    .sidecar("video_analyst_backend")
                    .expect("sidecar not found — add externalBin before tauri build")
                    .spawn()
                    .expect("failed to spawn backend");

                tauri::async_runtime::spawn(async move {
                    use tauri_plugin_shell::process::CommandEvent;
                    let mut rx = rx;
                    while let Some(event) = rx.recv().await {
                        match event {
                            CommandEvent::Stderr(line) => {
                                eprintln!("[backend] {}", String::from_utf8_lossy(&line))
                            }
                            CommandEvent::Error(e) => eprintln!("[backend error] {e}"),
                            _ => {}
                        }
                    }
                });

                *app.state::<BackendHandle>().0.lock().unwrap() = Some(child);
            }
            // In debug builds, `app` is unused — this reference suppresses the warning.
            #[cfg(debug_assertions)]
            let _ = &app;
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            // Utility
            commands::open_external,
            // Sessions
            commands::grpc_create_session,
            commands::grpc_list_sessions,
            commands::grpc_get_session,
            commands::grpc_rename_session,
            commands::grpc_delete_session,
            commands::grpc_get_chat_history,
            // Videos
            commands::grpc_upload_video,
            commands::grpc_list_videos,
            commands::grpc_get_video,
            commands::grpc_delete_video,
            commands::grpc_start_analysis,
            // Streaming (returns immediately; emits Tauri events)
            commands::grpc_send_message,
            commands::grpc_respond_clarification,
            commands::grpc_watch_progress,
        ])
        .build(tauri::generate_context!())
        .expect("error building tauri app")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                if let Some(child) = app.state::<BackendHandle>().0.lock().unwrap().take() {
                    let _ = child.kill();
                }
            }
        });
}
