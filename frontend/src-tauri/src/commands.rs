use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, State};
use tauri_plugin_shell::ShellExt;
use tokio::io::AsyncReadExt;

use crate::videoanalyst::chat::v1::{
    chat_response_event::Event as ChatEvent, tool_call_event::ToolPhase,
    CreateSessionRequest, DeleteSessionRequest, GetChatHistoryRequest,
    GetSessionRequest, ListSessionsRequest, RespondToClarificationRequest,
    SendMessageRequest, UpdateSessionRequest,
};
use crate::videoanalyst::common::v1::PaginationRequest;
use crate::videoanalyst::video::v1::{
    upload_video_request::Payload as UploadPayload, DeleteVideoRequest, GetVideoRequest,
    ListVideosRequest, StartAnalysisRequest, UploadVideoMetadata, UploadVideoRequest,
    WatchAnalysisProgressRequest,
};
use crate::{agent_kind_str, analysis_status_str, ts_opt, GrpcClients};

// ── JSON converters ───────────────────────────────────────────────────────────

fn video_to_json(v: &crate::videoanalyst::video::v1::VideoMetadata) -> Value {
    json!({
        "id": v.id,
        "filename": v.filename,
        "absolute_path": v.absolute_path,
        "file_size_bytes": v.file_size_bytes,
        "duration_seconds": if v.duration_seconds == 0.0 { Value::Null } else { v.duration_seconds.into() },
        "width":  if v.width  == 0 { Value::Null } else { v.width.into()  },
        "height": if v.height == 0 { Value::Null } else { v.height.into() },
        "fps":    if v.fps    == 0.0 { Value::Null } else { v.fps.into()  },
        "codec":  if v.codec.is_empty() { Value::Null } else { Value::String(v.codec.clone()) },
        "mime_type": v.mime_type,
        "analysis_status": analysis_status_str(v.analysis_status),
        "uploaded_at": ts_opt(v.uploaded_at.as_ref()),
        "analyzed_at": ts_opt(v.analyzed_at.as_ref()),
    })
}

fn session_to_json(s: &crate::videoanalyst::chat::v1::Session) -> Value {
    json!({
        "id": s.id,
        "title": s.title,
        "video_id": if s.video_id.is_empty() { Value::Null } else { Value::String(s.video_id.clone()) },
        "message_count": s.message_count,
        "created_at": ts_opt(s.created_at.as_ref()),
        "updated_at": ts_opt(s.updated_at.as_ref()),
    })
}

fn message_to_json(m: &crate::videoanalyst::chat::v1::Message) -> Value {
    let role = match m.role {
        1 => "user",
        2 => "assistant",
        3 => "system",
        _ => "user",
    };
    let meta = m.meta.as_ref();
    json!({
        "id": m.id,
        "session_id": m.session_id,
        "role": role,
        "content": m.content,
        "tools_called": meta.map(|m| m.tools_called.clone()).unwrap_or_default(),
        "confidence": meta.map(|m| m.confidence as f64),
        "was_clarification": meta.map(|m| m.was_clarification).unwrap_or(false),
        "created_at": ts_opt(m.created_at.as_ref()),
    })
}

fn chat_event_to_json(event: &crate::videoanalyst::chat::v1::ChatResponseEvent) -> Value {
    match &event.event {
        Some(ChatEvent::Thinking(e)) => json!({
            "type": "thinking",
            "agent": agent_kind_str(e.agent),
            "thought": e.thought,
            "confidence": e.confidence,
        }),
        Some(ChatEvent::Chunk(e)) => json!({
            "type": "chunk",
            "chunk": e.chunk,
        }),
        Some(ChatEvent::ToolCall(e)) => match e.phase() {
            ToolPhase::Starting => json!({
                "type": "tool_start",
                "tool": e.tool_name,
                "server": e.mcp_server,
            }),
            ToolPhase::Completed => json!({
                "type": "tool_done",
                "tool": e.tool_name,
                "server": e.mcp_server,
                "summary": e.result_summary,
            }),
            ToolPhase::Failed => json!({
                "type": "tool_fail",
                "tool": e.tool_name,
                "error": e.result_summary,
            }),
            _ => json!({"type": "unknown"}),
        },
        Some(ChatEvent::Clarification(e)) => json!({
            "type": "clarification",
            "clarification_id": e.clarification_id,
            "question": e.question,
            "options": e.options,
            "confidence": e.confidence,
        }),
        Some(ChatEvent::Complete(e)) => {
            let meta = e.meta.as_ref();
            json!({
                "type": "complete",
                "content": e.full_content,
                "confidence": meta.map(|m| m.confidence as f64).unwrap_or(0.0),
                "agent": meta.map(|m| agent_kind_str(m.agent_used)).unwrap_or("unknown"),
                "tools": meta.map(|m| m.tools_called.clone()).unwrap_or_default(),
                "files": e.generated_files.iter().map(|f| json!({
                    "type": f.file_type,
                    "path": f.absolute_path,
                })).collect::<Vec<_>>(),
                "message_id": e.message_id,
            })
        }
        Some(ChatEvent::Error(e)) => json!({
            "type": "error",
            "message": e.error.as_ref().map(|err| err.message.clone()).unwrap_or_default(),
            "code": "error",
        }),
        None => json!({"type": "unknown"}),
    }
}

fn progress_to_json(e: &crate::videoanalyst::video::v1::AnalysisProgressEvent) -> Value {
    json!({
        "stage":    e.stage_name,
        "progress": e.progress,
        "message":  e.message,
        "status":   analysis_status_str(e.status),
    })
}

// ── Utility ───────────────────────────────────────────────────────────────────

#[tauri::command]
pub fn open_external(app: AppHandle, url: String) -> Result<(), String> {
    app.shell().open(&url, None).map_err(|e| e.to_string())
}

// ── Session commands ──────────────────────────────────────────────────────────

#[tauri::command]
pub async fn grpc_create_session(
    state: State<'_, GrpcClients>,
    title: String,
    video_id: Option<String>,
) -> Result<Value, String> {
    let mut c = state.chat.clone();
    let resp = c
        .create_session(CreateSessionRequest {
            title,
            video_id: video_id.unwrap_or_default(),
        })
        .await
        .map_err(|e| e.to_string())?;
    Ok(session_to_json(
        resp.into_inner().session.as_ref().unwrap_or(&Default::default()),
    ))
}

#[tauri::command]
pub async fn grpc_list_sessions(
    state: State<'_, GrpcClients>,
    page: i32,
    page_size: i32,
) -> Result<Value, String> {
    let mut c = state.chat.clone();
    let resp = c
        .list_sessions(ListSessionsRequest {
            pagination: Some(PaginationRequest { page, page_size }),
        })
        .await
        .map_err(|e| e.to_string())?
        .into_inner();
    Ok(json!({
        "sessions": resp.sessions.iter().map(session_to_json).collect::<Vec<_>>(),
        "total": resp.pagination.map(|p| p.total_items).unwrap_or(0),
    }))
}

#[tauri::command]
pub async fn grpc_get_session(
    state: State<'_, GrpcClients>,
    id: String,
) -> Result<Value, String> {
    let mut c = state.chat.clone();
    let resp = c
        .get_session(GetSessionRequest { session_id: id })
        .await
        .map_err(|e| e.to_string())?;
    Ok(session_to_json(
        resp.into_inner().session.as_ref().unwrap_or(&Default::default()),
    ))
}

#[tauri::command]
pub async fn grpc_rename_session(
    state: State<'_, GrpcClients>,
    id: String,
    title: String,
) -> Result<Value, String> {
    let mut c = state.chat.clone();
    let resp = c
        .update_session(UpdateSessionRequest {
            session_id: id,
            title,
        })
        .await
        .map_err(|e| e.to_string())?;
    Ok(session_to_json(
        resp.into_inner().session.as_ref().unwrap_or(&Default::default()),
    ))
}

#[tauri::command]
pub async fn grpc_delete_session(
    state: State<'_, GrpcClients>,
    id: String,
) -> Result<Value, String> {
    let mut c = state.chat.clone();
    let resp = c
        .delete_session(DeleteSessionRequest { session_id: id })
        .await
        .map_err(|e| e.to_string())?;
    Ok(json!({ "success": resp.into_inner().success }))
}

#[tauri::command]
pub async fn grpc_get_chat_history(
    state: State<'_, GrpcClients>,
    session_id: String,
    page: i32,
    page_size: i32,
) -> Result<Value, String> {
    let mut c = state.chat.clone();
    let resp = c
        .get_chat_history(GetChatHistoryRequest {
            session_id,
            pagination: Some(PaginationRequest { page, page_size }),
        })
        .await
        .map_err(|e| e.to_string())?
        .into_inner();
    Ok(json!({
        "messages": resp.messages.iter().map(message_to_json).collect::<Vec<_>>(),
        "total": resp.pagination.map(|p| p.total_items).unwrap_or(0),
    }))
}

// ── Video commands ────────────────────────────────────────────────────────────

/// Reads a local file and streams it to the Python backend via gRPC UploadVideo.
/// `file_path` is the absolute path on disk (available from Tauri's File API or dialog).
#[tauri::command]
pub async fn grpc_upload_video(
    state: State<'_, GrpcClients>,
    file_path: String,
    mime_type: String,
) -> Result<Value, String> {
    let path = std::path::PathBuf::from(&file_path);
    let filename = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("video.mp4")
        .to_string();
    let file_meta = tokio::fs::metadata(&path)
        .await
        .map_err(|e| format!("stat failed: {e}"))?;
    let file_size = file_meta.len() as i64;

    let mut file = tokio::fs::File::open(&path)
        .await
        .map_err(|e| format!("open failed: {e}"))?;

    let (tx, rx) = tokio::sync::mpsc::channel::<UploadVideoRequest>(32);

    // Send the metadata frame first
    tx.send(UploadVideoRequest {
        payload: Some(UploadPayload::Metadata(UploadVideoMetadata {
            filename: filename.clone(),
            file_size_bytes: file_size,
            mime_type: mime_type.clone(),
        })),
    })
    .await
    .map_err(|e| e.to_string())?;

    // Stream file chunks in a background task; channel closes when task exits
    let tx2 = tx.clone();
    drop(tx); // keep only tx2 in the task
    tokio::spawn(async move {
        let mut buf = vec![0u8; 65_536];
        loop {
            match file.read(&mut buf).await {
                Ok(0) => break,
                Ok(n) => {
                    if tx2
                        .send(UploadVideoRequest {
                            payload: Some(UploadPayload::Chunk(buf[..n].to_vec())),
                        })
                        .await
                        .is_err()
                    {
                        break;
                    }
                }
                Err(_) => break,
            }
        }
        // tx2 drops here → channel closes → gRPC stream ends
    });

    let mut c = state.video.clone();
    let resp = c
        .upload_video(tokio_stream::wrappers::ReceiverStream::new(rx))
        .await
        .map_err(|e| e.to_string())?;

    let meta = resp.into_inner().metadata.unwrap_or_default();
    Ok(video_to_json(&meta))
}

#[tauri::command]
pub async fn grpc_list_videos(
    state: State<'_, GrpcClients>,
    page: i32,
    page_size: i32,
) -> Result<Value, String> {
    let mut c = state.video.clone();
    let resp = c
        .list_videos(ListVideosRequest {
            pagination: Some(PaginationRequest { page, page_size }),
        })
        .await
        .map_err(|e| e.to_string())?
        .into_inner();
    Ok(json!({
        "videos": resp.videos.iter().map(video_to_json).collect::<Vec<_>>(),
        "total": resp.pagination.map(|p| p.total_items).unwrap_or(0),
    }))
}

#[tauri::command]
pub async fn grpc_get_video(
    state: State<'_, GrpcClients>,
    id: String,
) -> Result<Value, String> {
    let mut c = state.video.clone();
    let resp = c
        .get_video(GetVideoRequest { video_id: id })
        .await
        .map_err(|e| e.to_string())?;
    Ok(video_to_json(
        &resp.into_inner().metadata.unwrap_or_default(),
    ))
}

#[tauri::command]
pub async fn grpc_delete_video(
    state: State<'_, GrpcClients>,
    id: String,
) -> Result<Value, String> {
    let mut c = state.video.clone();
    let resp = c
        .delete_video(DeleteVideoRequest { video_id: id })
        .await
        .map_err(|e| e.to_string())?;
    Ok(json!({ "success": resp.into_inner().success }))
}

#[tauri::command]
pub async fn grpc_start_analysis(
    state: State<'_, GrpcClients>,
    id: String,
    force_rerun: bool,
) -> Result<Value, String> {
    let mut c = state.video.clone();
    let resp = c
        .start_analysis(StartAnalysisRequest {
            video_id: id,
            analysis_types: vec![],
            force_rerun,
        })
        .await
        .map_err(|e| e.to_string())?
        .into_inner();
    Ok(json!({
        "analysis_id": resp.analysis_id,
        "was_cached":  resp.was_cached,
    }))
}

// ── Streaming commands ────────────────────────────────────────────────────────
//
// These return immediately and emit Tauri events on the given `stream_id` channel.
// The TypeScript side listens to `grpc-stream-<stream_id>` / `grpc-progress-<stream_id>`.
// A `{ "__stream_end__": true }` sentinel signals end-of-stream.

#[tauri::command]
pub async fn grpc_send_message(
    app: AppHandle,
    state: State<'_, GrpcClients>,
    session_id: String,
    content: String,
    video_id: Option<String>,
    stream_id: String,
) -> Result<(), String> {
    let mut c = state.chat.clone();
    let mut stream = c
        .send_message(SendMessageRequest {
            session_id,
            content,
            video_id: video_id.unwrap_or_default(),
        })
        .await
        .map_err(|e| e.to_string())?
        .into_inner();

    let event_name = format!("grpc-stream-{}", stream_id);

    tauri::async_runtime::spawn(async move {
        let mut message_id = String::new();

        while let Ok(Some(event)) = stream.message().await {
            if let Some(ChatEvent::Complete(ref c)) = event.event {
                message_id = c.message_id.clone();
            }
            let _ = app.emit(&event_name, chat_event_to_json(&event));
        }

        let _ = app.emit(&event_name, json!({ "type": "done", "message_id": message_id }));
        let _ = app.emit(&event_name, json!({ "__stream_end__": true }));
    });

    Ok(())
}

#[tauri::command]
pub async fn grpc_respond_clarification(
    app: AppHandle,
    state: State<'_, GrpcClients>,
    session_id: String,
    clarification_id: String,
    chosen_option: String,
    free_text: Option<String>,
    stream_id: String,
) -> Result<(), String> {
    let mut c = state.chat.clone();
    let mut stream = c
        .respond_to_clarification(RespondToClarificationRequest {
            session_id,
            clarification_id,
            chosen_option,
            free_text: free_text.unwrap_or_default(),
        })
        .await
        .map_err(|e| e.to_string())?
        .into_inner();

    let event_name = format!("grpc-stream-{}", stream_id);

    tauri::async_runtime::spawn(async move {
        let mut message_id = String::new();

        while let Ok(Some(event)) = stream.message().await {
            if let Some(ChatEvent::Complete(ref c)) = event.event {
                message_id = c.message_id.clone();
            }
            let _ = app.emit(&event_name, chat_event_to_json(&event));
        }

        let _ = app.emit(&event_name, json!({ "type": "done", "message_id": message_id }));
        let _ = app.emit(&event_name, json!({ "__stream_end__": true }));
    });

    Ok(())
}

#[tauri::command]
pub async fn grpc_watch_progress(
    app: AppHandle,
    state: State<'_, GrpcClients>,
    video_id: String,
    analysis_id: String,
    stream_id: String,
) -> Result<(), String> {
    let mut c = state.video.clone();
    let mut stream = c
        .watch_analysis_progress(WatchAnalysisProgressRequest {
            video_id,
            analysis_id,
        })
        .await
        .map_err(|e| e.to_string())?
        .into_inner();

    let event_name = format!("grpc-progress-{}", stream_id);

    tauri::async_runtime::spawn(async move {
        while let Ok(Some(event)) = stream.message().await {
            let payload = progress_to_json(&event);
            let terminal = event.status == 3 || event.status == 4; // COMPLETED | FAILED
            let _ = app.emit(&event_name, &payload);
            if terminal {
                break;
            }
        }
        let _ = app.emit(&event_name, json!({ "__stream_end__": true }));
    });

    Ok(())
}
