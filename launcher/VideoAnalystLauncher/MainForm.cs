using System.Diagnostics;

namespace VideoAnalystLauncher;

internal sealed partial class MainForm : Form
{
    private readonly BackendProcess         _backend = new();
    private readonly CancellationTokenSource _cts    = new();
    private readonly System.Windows.Forms.Timer _dotTimer = new() { Interval = 500 };
    private int _dotCount;

    public MainForm()
    {
        InitializeComponent();
        _dotTimer.Tick += (_, _) =>
        {
            _dotCount = (_dotCount + 1) % 4;
            lblDots.Text = new string('.', _dotCount);
        };
    }

    protected override async void OnLoad(EventArgs e)
    {
        base.OnLoad(e);
        _dotTimer.Start();
        await RunStartupSequenceAsync();
    }

    private async Task RunStartupSequenceAsync()
    {
        try
        {
            // ── 1. Check if a backend instance is already running ──────────
            SetStatus("Checking for existing backend");
            bool alreadyUp = await GrpcHealthChecker.IsAlreadyRunningAsync();

            if (alreadyUp)
            {
                Finish("Backend already running — opening browser");
                return;
            }

            // ── 2. Launch the packaged backend exe ─────────────────────────
            bool launched = _backend.Start();
            if (launched)
                SetStatus("Backend process started");
            else
                SetStatus("Backend exe not found — assuming dev mode");

            // ── 3. Poll gRPC until ready (30 s timeout) ────────────────────
            var progress = new Progress<string>(msg => SetStatus(msg));
            bool ready = await GrpcHealthChecker.WaitUntilReadyAsync(
                TimeSpan.FromSeconds(30),
                progress,
                _cts.Token);

            if (ready)
            {
                Finish("Backend ready — opening browser");
            }
            else
            {
                _dotTimer.Stop();
                SetStatus("Backend did not respond within 30 s");
                ShowTimeoutError();
            }
        }
        catch (OperationCanceledException)
        {
            // Form closed by user during startup
        }
        catch (Exception ex)
        {
            _dotTimer.Stop();
            SetStatus($"Error: {ex.Message}");
        }
    }

    private async void Finish(string message)
    {
        _dotTimer.Stop();
        lblDots.Text = string.Empty;
        SetStatus(message);

        OpenBrowser("http://localhost:5173");

        // Brief pause so the user sees the "ready" message before the window closes.
        await Task.Delay(1500, _cts.Token).ContinueWith(_ => { });
        Close();
    }

    private void SetStatus(string text)
    {
        if (InvokeRequired) { Invoke(() => SetStatus(text)); return; }
        lblStatus.Text = text;
    }

    private void ShowTimeoutError()
    {
        var result = MessageBox.Show(
            "The backend did not become ready within 30 seconds.\n\n" +
            "Would you like to open the log file for details?",
            "Video Analyst — Startup Timeout",
            MessageBoxButtons.YesNo,
            MessageBoxIcon.Error);

        if (result == DialogResult.Yes && File.Exists(_backend.LogPath))
            Process.Start(new ProcessStartInfo(_backend.LogPath) { UseShellExecute = true });

        Close();
    }

    private static void OpenBrowser(string url)
    {
        try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); }
        catch { /* no browser available */ }
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        _cts.Cancel();
        _dotTimer.Stop();
        _backend.Kill();
        _backend.Dispose();
        base.OnFormClosing(e);
    }
}
