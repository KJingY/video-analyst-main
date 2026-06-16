fn main() -> Result<(), Box<dyn std::error::Error>> {
    // Use the bundled protoc — no system install required.
    let protoc = protoc_bin_vendored::protoc_bin_path().expect("bundled protoc not found");
    std::env::set_var("PROTOC", protoc);

    tonic_build::configure()
        .build_server(false) // Python is the server; Rust is client-only
        .build_client(true)
        .compile_protos(
            &[
                "proto/common.proto",
                "proto/video_service.proto",
                "proto/chat_service.proto",
                "proto/report_service.proto",
            ],
            &["proto"], // include root — resolves `import "common.proto"`
        )?;

    tauri_build::build();
    Ok(())
}
