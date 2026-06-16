using System.Diagnostics;

namespace VideoAnalystLauncher;

/*
 * Manages the PyInstaller-packaged Python backend as a child process.
 *
 * PACKAGING THE BACKEND
 * ─────────────────────
 * From the repo root, with the .venv active:
 *
 *   cd backend
 *   pyinstaller --onefile --name video_analyst_backend ^
 *     --add-data "models;models" ^
 *     --add-data "src/database/migrations;src/database/migrations" ^
 *     main.py
 *
 * Copy the output:
 *   dist\video_analyst_backend.exe  →  launcher\backend\video_analyst_backend.exe
 *
 * The launcher looks for:
 *   <launcher exe dir>\backend\video_analyst_backend.exe
 *
 * If that file is absent the launcher assumes the backend is already
 * running externally (useful in dev).
 */
internal sealed class BackendProcess : IDisposable
{
    private Process?      _process;
    private StreamWriter? _log;
    private bool          _disposed;

    public string ExePath { get; } =
        Path.Combine(AppContext.BaseDirectory, "backend", "video_analyst_backend.exe");

    public string LogPath { get; } =
        Path.Combine(AppContext.BaseDirectory, "logs", "backend.log");

    /// <summary>
    /// Starts the backend executable.
    /// Returns <c>true</c> if a new process was launched,
    /// <c>false</c> if the exe was not found (dev / already-running case).
    /// </summary>
    public bool Start()
    {
        if (!File.Exists(ExePath))
            return false;

        Directory.CreateDirectory(Path.GetDirectoryName(LogPath)!);
        _log = new StreamWriter(LogPath, append: false) { AutoFlush = true };
        _log.WriteLine($"[launcher] {DateTime.Now:u}  starting {ExePath}");
        _log.WriteLine(new string('-', 60));

        var psi = new ProcessStartInfo
        {
            FileName               = ExePath,
            WorkingDirectory       = Path.GetDirectoryName(ExePath)!,
            UseShellExecute        = false,
            CreateNoWindow         = true,
            RedirectStandardOutput = true,
            RedirectStandardError  = true,
        };

        _process = new Process { StartInfo = psi, EnableRaisingEvents = true };
        _process.OutputDataReceived += (_, e) => { if (e.Data is not null) _log?.WriteLine($"[out] {e.Data}"); };
        _process.ErrorDataReceived  += (_, e) => { if (e.Data is not null) _log?.WriteLine($"[err] {e.Data}"); };
        _process.Exited             += (_, _) => _log?.WriteLine($"[launcher] process exited {DateTime.Now:u}");

        _process.Start();
        _process.BeginOutputReadLine();
        _process.BeginErrorReadLine();
        return true;
    }

    public void Kill()
    {
        if (_process is { HasExited: false })
        {
            try { _process.Kill(entireProcessTree: true); }
            catch { /* already dead */ }
        }
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        Kill();
        _log?.Flush();
        _log?.Dispose();
        _process?.Dispose();
    }
}
