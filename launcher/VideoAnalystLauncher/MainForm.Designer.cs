namespace VideoAnalystLauncher;

partial class MainForm
{
    private System.ComponentModel.IContainer components = null!;

    private System.Windows.Forms.Label       lblTitle      = null!;
    private System.Windows.Forms.Label       lblStatus     = null!;
    private System.Windows.Forms.Label       lblDots       = null!;
    private System.Windows.Forms.ProgressBar progressBar   = null!;

    protected override void Dispose(bool disposing)
    {
        if (disposing && (components != null))
            components.Dispose();
        base.Dispose(disposing);
    }

    private void InitializeComponent()
    {
        lblTitle    = new System.Windows.Forms.Label();
        lblStatus   = new System.Windows.Forms.Label();
        lblDots     = new System.Windows.Forms.Label();
        progressBar = new System.Windows.Forms.ProgressBar();
        SuspendLayout();

        // ── Form ─────────────────────────────────────────────────────────
        AutoScaleDimensions = new System.Drawing.SizeF(7F, 15F);
        AutoScaleMode       = System.Windows.Forms.AutoScaleMode.Font;
        BackColor           = System.Drawing.Color.FromArgb(13, 17, 23);
        ClientSize          = new System.Drawing.Size(420, 145);
        FormBorderStyle     = System.Windows.Forms.FormBorderStyle.FixedSingle;
        MaximizeBox         = false;
        StartPosition       = System.Windows.Forms.FormStartPosition.CenterScreen;
        Text                = "Video Analyst";
        Name                = "MainForm";

        // ── Title label ──────────────────────────────────────────────────
        lblTitle.AutoSize  = false;
        lblTitle.BackColor = System.Drawing.Color.Transparent;
        lblTitle.ForeColor = System.Drawing.Color.FromArgb(230, 230, 230);
        lblTitle.Font      = new System.Drawing.Font("Segoe UI", 14F, System.Drawing.FontStyle.Bold);
        lblTitle.Location  = new System.Drawing.Point(20, 18);
        lblTitle.Size      = new System.Drawing.Size(380, 30);
        lblTitle.Text      = "Video Analyst";
        lblTitle.Name      = "lblTitle";

        // ── Status label ─────────────────────────────────────────────────
        lblStatus.AutoSize  = false;
        lblStatus.BackColor = System.Drawing.Color.Transparent;
        lblStatus.ForeColor = System.Drawing.Color.FromArgb(139, 148, 158);
        lblStatus.Font      = new System.Drawing.Font("Segoe UI", 9F);
        lblStatus.Location  = new System.Drawing.Point(20, 60);
        lblStatus.Size      = new System.Drawing.Size(330, 20);
        lblStatus.Text      = "Starting…";
        lblStatus.Name      = "lblStatus";

        // ── Animated dots label ──────────────────────────────────────────
        lblDots.AutoSize  = false;
        lblDots.BackColor = System.Drawing.Color.Transparent;
        lblDots.ForeColor = System.Drawing.Color.FromArgb(139, 148, 158);
        lblDots.Font      = new System.Drawing.Font("Segoe UI", 9F);
        lblDots.Location  = new System.Drawing.Point(350, 60);
        lblDots.Size      = new System.Drawing.Size(50, 20);
        lblDots.Text      = string.Empty;
        lblDots.Name      = "lblDots";

        // ── Progress bar (marquee) ───────────────────────────────────────
        progressBar.Location             = new System.Drawing.Point(20, 95);
        progressBar.Size                 = new System.Drawing.Size(380, 8);
        progressBar.Style                = System.Windows.Forms.ProgressBarStyle.Marquee;
        progressBar.MarqueeAnimationSpeed = 30;
        progressBar.Name                 = "progressBar";

        Controls.AddRange(new Control[] { lblTitle, lblStatus, lblDots, progressBar });
        ResumeLayout(false);
    }
}
