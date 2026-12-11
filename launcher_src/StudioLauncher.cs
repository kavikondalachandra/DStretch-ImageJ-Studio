using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace DStretchStudioLauncher
{
    internal static class Program
    {
        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [STAThread]
        private static void Main(string[] args)
        {
            try
            {
                SetProcessDPIAware();
            }
            catch
            {
                // Ignore on older environments
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            bool noBrowser = false;
            if (args != null)
            {
                foreach (string arg in args)
                {
                    if (string.Equals(arg, "--no-browser", StringComparison.OrdinalIgnoreCase))
                    {
                        noBrowser = true;
                    }
                }
            }

            bool createdNew;
            using (Mutex mutex = new Mutex(true, "Local\\DStretchImageJStudio_DirectLauncher", out createdNew))
            {
                if (!createdNew)
                {
                    string existingUrl = LauncherState.ReadRunningUrl();
                    if (!string.IsNullOrEmpty(existingUrl) && StudioForm.CheckHealthOnce(existingUrl + "/_stcore/health"))
                    {
                        if (!noBrowser)
                        {
                            StudioForm.OpenUrlInBrowser(existingUrl);
                        }
                        return;
                    }

                    MessageBox.Show(
                        "DStretch x ImageJ Studio Launcher is already running.\nCheck your taskbar or system tray near the clock.",
                        "DStretch x ImageJ Studio",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Information
                    );
                    return;
                }

                Application.Run(new StudioForm(noBrowser));
            }
        }
    }

    internal static class LauncherState
    {
        private static string StateDir
        {
            get
            {
                string localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                return Path.Combine(localAppData, "DStretchImageJStudio");
            }
        }

        private static string StateFile
        {
            get { return Path.Combine(StateDir, "running_url.txt"); }
        }

        public static void SaveRunningUrl(string url)
        {
            try
            {
                Directory.CreateDirectory(StateDir);
                File.WriteAllText(StateFile, url, Encoding.UTF8);
            }
            catch
            {
            }
        }

        public static string ReadRunningUrl()
        {
            try
            {
                if (File.Exists(StateFile))
                {
                    return File.ReadAllText(StateFile, Encoding.UTF8).Trim();
                }
            }
            catch
            {
            }
            return string.Empty;
        }

        public static void ClearRunningUrl()
        {
            try
            {
                if (File.Exists(StateFile))
                {
                    File.Delete(StateFile);
                }
            }
            catch
            {
            }
        }
    }

    internal sealed class StudioForm : Form
    {
        private static readonly Color BgDark = Color.FromArgb(11, 17, 32);       // #0b1120
        private static readonly Color CardDark = Color.FromArgb(17, 24, 39);     // #111827
        private static readonly Color CardBorder = Color.FromArgb(30, 58, 138);  // #1e3a8a
        private static readonly Color TextPrimary = Color.FromArgb(241, 245, 249);
        private static readonly Color TextMuted = Color.FromArgb(148, 163, 184);
        private static readonly Color AccentCyan = Color.FromArgb(56, 189, 248); // #38bdf8
        private static readonly Color AccentCyanDark = Color.FromArgb(14, 165, 233);
        private static readonly Color StatusGreen = Color.FromArgb(34, 197, 94);
        private static readonly Color StatusAmber = Color.FromArgb(245, 158, 11);
        private static readonly Color StatusRed = Color.FromArgb(239, 68, 68);
        private static readonly Color BtnNeutral = Color.FromArgb(30, 41, 59);
        private static readonly Color BtnDanger = Color.FromArgb(127, 29, 29);

        private readonly string _rootDir;
        private readonly string _appPath;
        private readonly string _iconPath;
        private readonly bool _noBrowser;

        private Panel _statusDot;
        private Label _lblStatusTitle;
        private Label _lblStatusDetail;
        private LinkLabel _lnkUrl;
        private ProgressBar _progressBar;
        private Button _btnOpenBrowser;
        private Button _btnInstallOrRetry;
        private Button _btnStopExit;
        private Button _btnTray;
        private Button _btnShortcut;
        private Button _btnToggleLogs;
        private TextBox _txtLogs;
        private NotifyIcon _trayIcon;

        private Process _streamlitProcess;
        private ChildProcessJob _processJob;
        private string _pythonExe;
        private string _studioUrl;
        private volatile bool _isShuttingDown;
        private volatile bool _isRunning;
        private bool _logsExpanded;
        private Color _dotColor = StatusAmber;
        private Action _installOrRetryAction;

        private const int CollapsedHeight = 352;
        private const int ExpandedHeight = 528;

        public StudioForm(bool noBrowser)
        {
            _noBrowser = noBrowser;
            _rootDir = ResolveRootDirectory();
            _appPath = Path.Combine(_rootDir, "src", "app.py");
            _iconPath = Path.Combine(_rootDir, "assets", "studio_icon.ico");

            InitializeComponents();
            Shown += OnFormShown;
            FormClosing += OnFormClosing;
        }

        private static string ResolveRootDirectory()
        {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            if (File.Exists(Path.Combine(baseDir, "src", "app.py")))
            {
                return baseDir;
            }
            DirectoryInfo parent = Directory.GetParent(baseDir);
            if (parent != null && File.Exists(Path.Combine(parent.FullName, "src", "app.py")))
            {
                return parent.FullName;
            }
            return baseDir;
        }

        private void InitializeComponents()
        {
            Text = "DStretch x ImageJ Studio";
            StartPosition = FormStartPosition.CenterScreen;
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            BackColor = BgDark;
            ForeColor = TextPrimary;
            Font = new Font("Segoe UI", 9.5F, FontStyle.Regular);
            ClientSize = new Size(520, CollapsedHeight);

            Icon appIcon = LoadAppIcon();
            if (appIcon != null)
            {
                Icon = appIcon;
            }

            // Header Panel
            PictureBox picLogo = new PictureBox();
            picLogo.Location = new Point(22, 18);
            picLogo.Size = new Size(44, 44);
            picLogo.SizeMode = PictureBoxSizeMode.Zoom;
            if (appIcon != null)
            {
                picLogo.Image = appIcon.ToBitmap();
            }
            Controls.Add(picLogo);

            Label lblTitle = new Label();
            lblTitle.Text = "DStretch × ImageJ Studio";
            lblTitle.Font = new Font("Segoe UI", 14.5F, FontStyle.Bold);
            lblTitle.ForeColor = TextPrimary;
            lblTitle.AutoSize = true;
            lblTitle.Location = new Point(76, 17);
            Controls.Add(lblTitle);

            Label lblSubtitle = new Label();
            lblSubtitle.Text = "Scientific Decorrelation Stretch v8.02  •  ImageJ 1.51j Workbench";
            lblSubtitle.Font = new Font("Segoe UI", 8.8F, FontStyle.Regular);
            lblSubtitle.ForeColor = TextMuted;
            lblSubtitle.AutoSize = true;
            lblSubtitle.Location = new Point(78, 45);
            Controls.Add(lblSubtitle);

            // Status Card
            Panel card = new Panel();
            card.Location = new Point(22, 78);
            card.Size = new Size(476, 118);
            card.BackColor = CardDark;
            card.Paint += delegate(object s, PaintEventArgs e)
            {
                using (Pen p = new Pen(CardBorder, 1))
                {
                    e.Graphics.DrawRectangle(p, 0, 0, card.Width - 1, card.Height - 1);
                }
            };
            Controls.Add(card);

            _statusDot = new Panel();
            _statusDot.Location = new Point(16, 18);
            _statusDot.Size = new Size(14, 14);
            _statusDot.BackColor = Color.Transparent;
            _statusDot.Paint += delegate(object s, PaintEventArgs e)
            {
                e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
                using (SolidBrush b = new SolidBrush(_dotColor))
                {
                    e.Graphics.FillEllipse(b, 1, 1, 11, 11);
                }
            };
            card.Controls.Add(_statusDot);

            _lblStatusTitle = new Label();
            _lblStatusTitle.Text = "Initializing Studio...";
            _lblStatusTitle.Font = new Font("Segoe UI", 11F, FontStyle.Bold);
            _lblStatusTitle.ForeColor = TextPrimary;
            _lblStatusTitle.Location = new Point(38, 13);
            _lblStatusTitle.Size = new Size(422, 24);
            card.Controls.Add(_lblStatusTitle);

            _lblStatusDetail = new Label();
            _lblStatusDetail.Text = "Checking Python environment and preparing local server...";
            _lblStatusDetail.Font = new Font("Segoe UI", 9F, FontStyle.Regular);
            _lblStatusDetail.ForeColor = TextMuted;
            _lblStatusDetail.Location = new Point(38, 40);
            _lblStatusDetail.Size = new Size(422, 22);
            card.Controls.Add(_lblStatusDetail);

            _lnkUrl = new LinkLabel();
            _lnkUrl.Text = "";
            _lnkUrl.Font = new Font("Segoe UI", 9.5F, FontStyle.Bold);
            _lnkUrl.LinkColor = AccentCyan;
            _lnkUrl.ActiveLinkColor = Color.White;
            _lnkUrl.VisitedLinkColor = AccentCyan;
            _lnkUrl.Location = new Point(38, 66);
            _lnkUrl.Size = new Size(422, 20);
            _lnkUrl.Visible = false;
            _lnkUrl.LinkClicked += delegate
            {
                if (!string.IsNullOrEmpty(_studioUrl))
                {
                    OpenUrlInBrowser(_studioUrl);
                }
            };
            card.Controls.Add(_lnkUrl);

            _progressBar = new ProgressBar();
            _progressBar.Location = new Point(16, 94);
            _progressBar.Size = new Size(444, 10);
            _progressBar.Style = ProgressBarStyle.Marquee;
            _progressBar.MarqueeAnimationSpeed = 28;
            card.Controls.Add(_progressBar);

            // Primary Action Buttons
            _btnOpenBrowser = CreateStyledButton("Open in Browser", AccentCyanDark, Color.White, 22, 212, 286, 40);
            _btnOpenBrowser.Font = new Font("Segoe UI", 9.8F, FontStyle.Bold);
            _btnOpenBrowser.Enabled = false;
            _btnOpenBrowser.Click += delegate
            {
                if (!string.IsNullOrEmpty(_studioUrl))
                {
                    OpenUrlInBrowser(_studioUrl);
                }
            };
            Controls.Add(_btnOpenBrowser);

            _btnStopExit = CreateStyledButton("Stop && Exit", BtnDanger, Color.White, 320, 212, 178, 40);
            _btnStopExit.Font = new Font("Segoe UI", 9.5F, FontStyle.Bold);
            _btnStopExit.Click += delegate { Close(); };
            Controls.Add(_btnStopExit);

            // Contextual Install/Retry button (shown only if deps missing or startup failed)
            _btnInstallOrRetry = CreateStyledButton("Install Missing Packages", AccentCyanDark, Color.White, 22, 212, 286, 40);
            _btnInstallOrRetry.Font = new Font("Segoe UI", 9.3F, FontStyle.Bold);
            _btnInstallOrRetry.Visible = false;
            _btnInstallOrRetry.Click += delegate
            {
                if (_installOrRetryAction != null)
                {
                    _installOrRetryAction();
                }
            };
            Controls.Add(_btnInstallOrRetry);

            // Secondary Utilities Row
            _btnTray = CreateStyledButton("Minimize to Tray", BtnNeutral, TextMuted, 22, 264, 152, 32);
            _btnTray.Font = new Font("Segoe UI", 8.8F, FontStyle.Regular);
            _btnTray.Click += delegate { MinimizeToTray(); };
            Controls.Add(_btnTray);

            _btnShortcut = CreateStyledButton("Desktop Shortcut", BtnNeutral, TextMuted, 184, 264, 152, 32);
            _btnShortcut.Font = new Font("Segoe UI", 8.8F, FontStyle.Regular);
            _btnShortcut.Click += delegate { CreateDesktopShortcut(); };
            Controls.Add(_btnShortcut);

            _btnToggleLogs = CreateStyledButton("Show Logs", BtnNeutral, TextMuted, 346, 264, 152, 32);
            _btnToggleLogs.Font = new Font("Segoe UI", 8.8F, FontStyle.Regular);
            _btnToggleLogs.Click += delegate { ToggleLogs(); };
            Controls.Add(_btnToggleLogs);

            // Footer Hint
            Label lblHint = new Label();
            lblHint.Text = "Closing this window stops the background Studio server cleanly. Use 'Minimize to Tray' to keep running.";
            lblHint.Font = new Font("Segoe UI", 8F, FontStyle.Regular);
            lblHint.ForeColor = TextMuted;
            lblHint.Location = new Point(22, 310);
            lblHint.Size = new Size(476, 30);
            Controls.Add(lblHint);

            // Expandable Log Box
            _txtLogs = new TextBox();
            _txtLogs.Location = new Point(22, 352);
            _txtLogs.Size = new Size(476, 158);
            _txtLogs.Multiline = true;
            _txtLogs.ReadOnly = true;
            _txtLogs.ScrollBars = ScrollBars.Vertical;
            _txtLogs.BackColor = Color.FromArgb(7, 11, 20);
            _txtLogs.ForeColor = Color.FromArgb(203, 213, 225);
            _txtLogs.BorderStyle = BorderStyle.FixedSingle;
            _txtLogs.Font = new Font("Consolas", 8.5F, FontStyle.Regular);
            _txtLogs.Visible = false;
            Controls.Add(_txtLogs);

            // System Tray Icon
            ContextMenu trayMenu = new ContextMenu();
            trayMenu.MenuItems.Add("Open Studio in Browser", delegate
            {
                if (!string.IsNullOrEmpty(_studioUrl))
                {
                    OpenUrlInBrowser(_studioUrl);
                }
            });
            trayMenu.MenuItems.Add("Show Launcher Window", delegate { RestoreFromTray(); });
            trayMenu.MenuItems.Add("-");
            trayMenu.MenuItems.Add("Stop Studio & Exit", delegate { Close(); });

            _trayIcon = new NotifyIcon();
            _trayIcon.Text = "DStretch x ImageJ Studio";
            _trayIcon.Icon = appIcon ?? SystemIcons.Application;
            _trayIcon.ContextMenu = trayMenu;
            _trayIcon.Visible = false;
            _trayIcon.DoubleClick += delegate { RestoreFromTray(); };
        }

        private Icon LoadAppIcon()
        {
            try
            {
                if (File.Exists(_iconPath))
                {
                    return new Icon(_iconPath);
                }
                return Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            }
            catch
            {
                return null;
            }
        }

        private static Button CreateStyledButton(string text, Color back, Color fore, int x, int y, int w, int h)
        {
            Button btn = new Button();
            btn.Text = text;
            btn.BackColor = back;
            btn.ForeColor = fore;
            btn.FlatStyle = FlatStyle.Flat;
            btn.FlatAppearance.BorderSize = 1;
            btn.FlatAppearance.BorderColor = Color.FromArgb(51, 65, 85);
            btn.Location = new Point(x, y);
            btn.Size = new Size(w, h);
            btn.Cursor = Cursors.Hand;
            return btn;
        }

        private void OnFormShown(object sender, EventArgs e)
        {
            Thread worker = new Thread(StartStudioWorkflow);
            worker.IsBackground = true;
            worker.Start();
        }

        private void StartStudioWorkflow()
        {
            if (!File.Exists(_appPath))
            {
                SetErrorState(
                    "Studio files not found",
                    "Expected src\\app.py inside: " + _rootDir,
                    false
                );
                return;
            }

            SetStatus(StatusAmber, "Locating Python runtime...", "Checking virtual environments and system Python...", true);
            _pythonExe = FindPythonExecutable();
            if (string.IsNullOrEmpty(_pythonExe))
            {
                AppendLog("[ERROR] Could not locate a working Python 3 interpreter.");
                SetErrorState(
                    "Python 3 is required",
                    "Python was not found on this PC. Click below to download Python 3.",
                    false,
                    "Download Python",
                    delegate { OpenUrlInBrowser("https://www.python.org/downloads/"); }
                );
                return;
            }

            AppendLog("[INFO] Using Python: " + _pythonExe);
            SetStatus(StatusAmber, "Checking Studio dependencies...", "Verifying Streamlit and scientific libraries...", true);

            if (!TestPythonImports(_pythonExe))
            {
                AppendLog("[WARN] Missing required Python packages (streamlit/dependencies).");
                SetErrorState(
                    "Dependencies not installed",
                    "Click 'Install Packages' to set up Streamlit & DStretch libraries automatically.",
                    false,
                    "Install Packages",
                    delegate { RunPipInstallAsync(); }
                );
                return;
            }

            LaunchStreamlitServer();
        }

        private void RunPipInstallAsync()
        {
            _btnInstallOrRetry.Visible = false;
            _btnOpenBrowser.Visible = true;
            _btnOpenBrowser.Enabled = false;
            SetStatus(StatusAmber, "Installing required packages...", "Running pip install -r requirements.txt (please wait)...", true);

            Thread installThread = new Thread(delegate()
            {
                try
                {
                    string reqFile = Path.Combine(_rootDir, "requirements.txt");
                    string args = File.Exists(reqFile)
                        ? "-m pip install -r \"" + reqFile + "\""
                        : "-m pip install streamlit numpy scipy pillow pillow-heif pandas matplotlib python-docx";

                    ProcessStartInfo psi = new ProcessStartInfo(_pythonExe, args);
                    psi.WorkingDirectory = _rootDir;
                    psi.UseShellExecute = false;
                    psi.CreateNoWindow = true;
                    psi.RedirectStandardOutput = true;
                    psi.RedirectStandardError = true;

                    using (Process p = Process.Start(psi))
                    {
                        p.OutputDataReceived += delegate(object s, DataReceivedEventArgs ev)
                        {
                            if (!string.IsNullOrEmpty(ev.Data)) AppendLog(ev.Data);
                        };
                        p.ErrorDataReceived += delegate(object s, DataReceivedEventArgs ev)
                        {
                            if (!string.IsNullOrEmpty(ev.Data)) AppendLog(ev.Data);
                        };
                        p.BeginOutputReadLine();
                        p.BeginErrorReadLine();
                        p.WaitForExit();

                        if (p.ExitCode == 0 && TestPythonImports(_pythonExe))
                        {
                            LaunchStreamlitServer();
                        }
                        else
                        {
                            SetErrorState(
                                "Package installation failed",
                                "Open 'Show Logs' for details, or check your internet connection.",
                                true
                            );
                        }
                    }
                }
                catch (Exception ex)
                {
                    AppendLog("[ERROR] pip install failed: " + ex.Message);
                    SetErrorState("Package installation failed", ex.Message, true);
                }
            });
            installThread.IsBackground = true;
            installThread.Start();
        }

        private void LaunchStreamlitServer()
        {
            if (_isShuttingDown) return;

            int port = FindFreePort(8501, 20);
            if (port < 0)
            {
                SetErrorState("No free network port", "Ports 8501-8520 are all in use.", true);
                return;
            }

            _studioUrl = "http://127.0.0.1:" + port.ToString();
            string healthUrl = _studioUrl + "/_stcore/health";

            SetStatus(StatusAmber, "Starting DStretch × ImageJ Studio...", "Booting local web server on " + _studioUrl + "...", true);
            AppendLog("[INFO] Launching Streamlit on " + _studioUrl);

            try
            {
                string args = string.Format(
                    "-u -m streamlit run \"{0}\" --server.port {1} --server.address 127.0.0.1 --server.headless true",
                    _appPath,
                    port
                );

                ProcessStartInfo psi = new ProcessStartInfo(_pythonExe, args);
                psi.WorkingDirectory = _rootDir;
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true;
                psi.RedirectStandardError = true;
                psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
                psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";

                _streamlitProcess = new Process();
                _streamlitProcess.StartInfo = psi;
                _streamlitProcess.EnableRaisingEvents = true;
                _streamlitProcess.OutputDataReceived += delegate(object s, DataReceivedEventArgs ev)
                {
                    if (!string.IsNullOrEmpty(ev.Data)) AppendLog(ev.Data);
                };
                _streamlitProcess.ErrorDataReceived += delegate(object s, DataReceivedEventArgs ev)
                {
                    if (!string.IsNullOrEmpty(ev.Data)) AppendLog(ev.Data);
                };
                _streamlitProcess.Exited += delegate
                {
                    if (!_isShuttingDown)
                    {
                        _isRunning = false;
                        LauncherState.ClearRunningUrl();
                        SetErrorState(
                            "Studio server stopped",
                            "The background server exited unexpectedly. Check logs or retry.",
                            true
                        );
                    }
                };

                _streamlitProcess.Start();
                try
                {
                    if (_processJob == null) _processJob = new ChildProcessJob();
                    _processJob.AddProcess(_streamlitProcess);
                }
                catch
                {
                }
                _streamlitProcess.BeginOutputReadLine();
                _streamlitProcess.BeginErrorReadLine();
            }
            catch (Exception ex)
            {
                AppendLog("[ERROR] Failed to start server: " + ex.Message);
                SetErrorState("Failed to start Studio", ex.Message, true);
                return;
            }

            // Wait for Streamlit health endpoint
            DateTime deadline = DateTime.UtcNow.AddSeconds(40);
            bool healthy = false;
            while (DateTime.UtcNow < deadline && !_isShuttingDown)
            {
                if (_streamlitProcess == null || _streamlitProcess.HasExited)
                {
                    return;
                }
                if (CheckHealthOnce(healthUrl))
                {
                    healthy = true;
                    break;
                }
                Thread.Sleep(300);
            }

            if (_isShuttingDown) return;

            if (healthy)
            {
                _isRunning = true;
                LauncherState.SaveRunningUrl(_studioUrl);
                AppendLog("[READY] Studio is live at " + _studioUrl);
                SetReadyState(_studioUrl);
                if (!_noBrowser)
                {
                    OpenUrlInBrowser(_studioUrl);
                }
            }
            else
            {
                AppendLog("[WARN] Health check timed out after 40s.");
                SetErrorState(
                    "Server took too long to respond",
                    "Check 'Show Logs' for details, or click Retry.",
                    true
                );
            }
        }

        private string FindPythonExecutable()
        {
            List<string> candidates = new List<string>();
            candidates.Add(Path.Combine(_rootDir, ".venv", "Scripts", "python.exe"));
            candidates.Add(Path.Combine(_rootDir, "venv", "Scripts", "python.exe"));
            candidates.Add("python");

            string[] searchRoots = new string[]
            {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python"),
                Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles)
            };
            foreach (string searchRoot in searchRoots)
            {
                if (!Directory.Exists(searchRoot)) continue;
                try
                {
                    foreach (string dir in Directory.GetDirectories(searchRoot, "Python3*"))
                    {
                        candidates.Add(Path.Combine(dir, "python.exe"));
                    }
                }
                catch
                {
                }
            }

            foreach (string candidate in candidates)
            {
                if (candidate != "python" && !File.Exists(candidate))
                {
                    continue;
                }

                string resolved = ProbePythonExe(candidate, "-c \"import sys; print(sys.executable)\"");
                if (!string.IsNullOrEmpty(resolved))
                {
                    return resolved;
                }
            }

            // Fallback to py -3 launcher
            string fromPy = ProbePythonExe("py", "-3 -c \"import sys; print(sys.executable)\"");
            if (!string.IsNullOrEmpty(fromPy))
            {
                return fromPy;
            }

            return null;
        }

        private static string ProbePythonExe(string exe, string args)
        {
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(exe, args);
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true;
                psi.RedirectStandardError = true;
                using (Process p = Process.Start(psi))
                {
                    string output = p.StandardOutput.ReadToEnd().Trim();
                    p.WaitForExit(4000);
                    if (p.ExitCode == 0 && !string.IsNullOrEmpty(output) && File.Exists(output))
                    {
                        return output;
                    }
                }
            }
            catch
            {
            }
            return null;
        }

        private bool TestPythonImports(string pythonExe)
        {
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(
                    pythonExe,
                    "-c \"import streamlit, numpy, scipy, PIL, pandas, matplotlib, docx\""
                );
                psi.WorkingDirectory = _rootDir;
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.RedirectStandardError = true;
                using (Process p = Process.Start(psi))
                {
                    string err = p.StandardError.ReadToEnd();
                    p.WaitForExit(8000);
                    if (p.ExitCode != 0 && !string.IsNullOrEmpty(err))
                    {
                        AppendLog("[CHECK] " + err.Trim());
                    }
                    return p.ExitCode == 0;
                }
            }
            catch (Exception ex)
            {
                AppendLog("[CHECK] " + ex.Message);
                return false;
            }
        }

        private static int FindFreePort(int preferred, int span)
        {
            for (int port = preferred; port < preferred + span; port++)
            {
                try
                {
                    TcpListener listener = new TcpListener(IPAddress.Loopback, port);
                    listener.Start();
                    listener.Stop();
                    return port;
                }
                catch
                {
                }
            }
            return -1;
        }

        public static bool CheckHealthOnce(string healthUrl)
        {
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create(healthUrl);
                req.Timeout = 1500;
                req.ReadWriteTimeout = 1500;
                req.Method = "GET";
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                {
                    return resp.StatusCode == HttpStatusCode.OK;
                }
            }
            catch
            {
                return false;
            }
        }

        public static void OpenUrlInBrowser(string url)
        {
            try
            {
                Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "Could not open your web browser automatically.\nPlease open this address manually:\n\n" + url + "\n\n(" + ex.Message + ")",
                    "DStretch x ImageJ Studio",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Warning
                );
            }
        }

        private void CreateDesktopShortcut()
        {
            try
            {
                string exePath = Application.ExecutablePath;
                string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                string lnkPath = Path.Combine(desktop, "DStretch x ImageJ Studio.lnk");
                string iconArg = File.Exists(_iconPath) ? _iconPath : exePath;

                string psScript = string.Format(
                    "$ws = New-Object -ComObject WScript.Shell; " +
                    "$sc = $ws.CreateShortcut('{0}'); " +
                    "$sc.TargetPath = '{1}'; " +
                    "$sc.WorkingDirectory = '{2}'; " +
                    "$sc.IconLocation = '{3}'; " +
                    "$sc.Description = 'Launch DStretch x ImageJ Studio'; " +
                    "$sc.Save()",
                    lnkPath.Replace("'", "''"),
                    exePath.Replace("'", "''"),
                    _rootDir.Replace("'", "''"),
                    iconArg.Replace("'", "''")
                );

                ProcessStartInfo psi = new ProcessStartInfo(
                    "powershell.exe",
                    "-NoProfile -ExecutionPolicy Bypass -Command \"" + psScript.Replace("\"", "\\\"") + "\""
                );
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                using (Process p = Process.Start(psi))
                {
                    p.WaitForExit(5000);
                    if (p.ExitCode == 0 && File.Exists(lnkPath))
                    {
                        MessageBox.Show(
                            "Desktop shortcut created:\n" + lnkPath,
                            "DStretch x ImageJ Studio",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Information
                        );
                        return;
                    }
                }
                MessageBox.Show("Could not create Desktop shortcut.", "DStretch x ImageJ Studio", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
            catch (Exception ex)
            {
                MessageBox.Show("Error creating shortcut:\n" + ex.Message, "DStretch x ImageJ Studio", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        private void MinimizeToTray()
        {
            _trayIcon.Visible = true;
            Hide();
            _trayIcon.ShowBalloonTip(
                2200,
                "DStretch x ImageJ Studio",
                _isRunning
                    ? "Studio is running at " + _studioUrl + ". Double-click tray icon to restore."
                    : "Studio launcher minimized to tray.",
                ToolTipIcon.Info
            );
        }

        private void RestoreFromTray()
        {
            Show();
            WindowState = FormWindowState.Normal;
            Activate();
            _trayIcon.Visible = false;
        }

        private void ToggleLogs()
        {
            _logsExpanded = !_logsExpanded;
            _txtLogs.Visible = _logsExpanded;
            _btnToggleLogs.Text = _logsExpanded ? "Hide Logs" : "Show Logs";
            ClientSize = new Size(520, _logsExpanded ? ExpandedHeight : CollapsedHeight);
        }

        private void SetStatus(Color dotColor, string title, string detail, bool showMarquee)
        {
            if (IsDisposed) return;
            if (InvokeRequired)
            {
                BeginInvoke((Action)delegate { SetStatus(dotColor, title, detail, showMarquee); });
                return;
            }

            _dotColor = dotColor;
            _statusDot.Invalidate();
            _lblStatusTitle.Text = title;
            _lblStatusDetail.Text = detail;
            _progressBar.Visible = showMarquee;
            _lnkUrl.Visible = false;
        }

        private void SetReadyState(string url)
        {
            if (IsDisposed) return;
            if (InvokeRequired)
            {
                BeginInvoke((Action)delegate { SetReadyState(url); });
                return;
            }

            _dotColor = StatusGreen;
            _statusDot.Invalidate();
            _lblStatusTitle.Text = "Studio is Running";
            _lblStatusDetail.Text = "Opened automatically in your web browser. Keep launcher open while working.";
            _lnkUrl.Text = url;
            _lnkUrl.Visible = true;
            _progressBar.Visible = false;
            _btnInstallOrRetry.Visible = false;
            _btnOpenBrowser.Visible = true;
            _btnOpenBrowser.Enabled = true;
        }

        private void SetErrorState(string title, string detail, bool offerRetry, string customBtnText = null, Action customAction = null)
        {
            if (IsDisposed) return;
            if (InvokeRequired)
            {
                BeginInvoke((Action)delegate { SetErrorState(title, detail, offerRetry, customBtnText, customAction); });
                return;
            }

            _dotColor = StatusRed;
            _statusDot.Invalidate();
            _lblStatusTitle.Text = title;
            _lblStatusDetail.Text = detail;
            _progressBar.Visible = false;
            _lnkUrl.Visible = false;
            _btnOpenBrowser.Enabled = false;

            if (customAction != null && !string.IsNullOrEmpty(customBtnText))
            {
                _btnOpenBrowser.Visible = false;
                _btnInstallOrRetry.Text = customBtnText;
                _installOrRetryAction = customAction;
                _btnInstallOrRetry.Visible = true;
            }
            else if (offerRetry)
            {
                _btnOpenBrowser.Visible = false;
                _btnInstallOrRetry.Text = "Retry Launch";
                _installOrRetryAction = delegate
                {
                    _btnInstallOrRetry.Visible = false;
                    _btnOpenBrowser.Visible = true;
                    Thread retryThread = new Thread(StartStudioWorkflow);
                    retryThread.IsBackground = true;
                    retryThread.Start();
                };
                _btnInstallOrRetry.Visible = true;
            }
        }

        private void AppendLog(string line)
        {
            if (IsDisposed) return;
            if (InvokeRequired)
            {
                BeginInvoke((Action)delegate { AppendLog(line); });
                return;
            }

            if (_txtLogs.TextLength > 32000)
            {
                _txtLogs.Text = _txtLogs.Text.Substring(_txtLogs.TextLength - 16000);
            }
            _txtLogs.AppendText(line + Environment.NewLine);
        }

        private void OnFormClosing(object sender, FormClosingEventArgs e)
        {
            _isShuttingDown = true;
            _isRunning = false;
            LauncherState.ClearRunningUrl();

            if (_trayIcon != null)
            {
                _trayIcon.Visible = false;
                _trayIcon.Dispose();
            }

            StopStreamlitProcess();
            if (_processJob != null)
            {
                _processJob.Dispose();
                _processJob = null;
            }
        }

        private void StopStreamlitProcess()
        {
            Process proc = _streamlitProcess;
            _streamlitProcess = null;
            if (proc == null) return;

            try
            {
                if (!proc.HasExited)
                {
                    KillProcessTree(proc.Id);
                }
            }
            catch
            {
            }
            finally
            {
                try { proc.Dispose(); } catch { }
            }
        }

        private static void KillProcessTree(int pid)
        {
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo("taskkill", "/T /F /PID " + pid.ToString());
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                using (Process tk = Process.Start(psi))
                {
                    tk.WaitForExit(4000);
                }
            }
            catch
            {
            }
        }
    }

    internal sealed class ChildProcessJob : IDisposable
    {
        private IntPtr _handle;

        public ChildProcessJob()
        {
            _handle = CreateJobObject(IntPtr.Zero, null);
            if (_handle == IntPtr.Zero) return;

            JOBOBJECT_BASIC_LIMIT_INFORMATION info = new JOBOBJECT_BASIC_LIMIT_INFORMATION();
            info.LimitFlags = 0x2000; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE

            JOBOBJECT_EXTENDED_LIMIT_INFORMATION extendedInfo = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
            extendedInfo.BasicLimitInformation = info;

            int length = Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION));
            IntPtr ptr = Marshal.AllocHGlobal(length);
            try
            {
                Marshal.StructureToPtr(extendedInfo, ptr, false);
                SetInformationJobObject(_handle, 9, ptr, (uint)length); // JobObjectExtendedLimitInformation = 9
            }
            finally
            {
                Marshal.FreeHGlobal(ptr);
            }
        }

        public void AddProcess(Process process)
        {
            if (_handle != IntPtr.Zero && process != null && !process.HasExited)
            {
                AssignProcessToJobObject(_handle, process.Handle);
            }
        }

        public void Dispose()
        {
            if (_handle != IntPtr.Zero)
            {
                CloseHandle(_handle);
                _handle = IntPtr.Zero;
            }
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        private static extern IntPtr CreateJobObject(IntPtr lpJobAttributes, string lpName);

        [DllImport("kernel32.dll")]
        private static extern bool SetInformationJobObject(IntPtr hJob, int infoType, IntPtr lpJobObjectInfo, uint cbJobObjectInfoLength);

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool CloseHandle(IntPtr hObject);

        [StructLayout(LayoutKind.Sequential)]
        private struct JOBOBJECT_BASIC_LIMIT_INFORMATION
        {
            public long PerProcessUserTimeLimit;
            public long PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize;
            public UIntPtr MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass;
            public uint SchedulingClass;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct IO_COUNTERS
        {
            public ulong ReadOperationCount;
            public ulong WriteOperationCount;
            public ulong OtherOperationCount;
            public ulong ReadTransferCount;
            public ulong WriteTransferCount;
            public ulong OtherTransferCount;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        {
            public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
            public IO_COUNTERS IoInfo;
            public UIntPtr ProcessMemoryLimit;
            public UIntPtr JobMemoryLimit;
            public UIntPtr PeakProcessMemoryUsed;
            public UIntPtr PeakJobMemoryUsed;
        }
    }
}
