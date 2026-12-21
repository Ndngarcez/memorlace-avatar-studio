using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("Estúdio de Avatares")]
[assembly: AssemblyDescription("Estúdio de Avatares do Memorlace")]
[assembly: AssemblyProduct("Memorlace")]
[assembly: AssemblyCompany("Memorlace")]
[assembly: AssemblyVersion("1.0.1.0")]

internal static class EstudioLauncher
{
    [STAThread]
    private static int Main(string[] args)
    {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        if (args.Length == 1 && args[0] == "--check")
        {
            return File.Exists(Path.Combine(folder, "gradio_app.py")) &&
                   File.Exists(Path.Combine(folder, "Setup-Estudio.ps1")) &&
                   File.Exists(Path.Combine(folder, "dependencias", "uv.exe")) ? 0 : 1;
        }

        bool firstInstance;
        using (var mutex = new Mutex(true, "Local\\MemorlaceEstudioLauncher", out firstInstance))
        {
            if (!firstInstance) return 0;
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new LauncherWindow(folder));
            return 0;
        }
    }

    private sealed class LauncherWindow : Form
    {
        private readonly string folder;
        private readonly string cache;
        private readonly string readyFile;
        private readonly Label status;
        private readonly ProgressBar progress;
        private readonly Button close;
        private bool working;

        internal LauncherWindow(string folder)
        {
            this.folder = folder;
            cache = Path.Combine(folder, ".cache");
            readyFile = Path.Combine(cache, "estudio-url");
            Text = "Estúdio de Avatares — Memorlace";
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(506, 226);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            Font = new Font("Segoe UI", 10);
            BackColor = Color.FromArgb(245, 248, 253);
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);

            var title = new Label { Text = "Estúdio de Avatares", Location = new Point(24, 21),
                Size = new Size(450, 41), Font = new Font("Segoe UI Semibold", 21), ForeColor = Color.FromArgb(23, 37, 65) };
            status = new Label { Text = "A verificar a instalação…", Location = new Point(28, 79), Size = new Size(447, 64) };
            progress = new ProgressBar { Location = new Point(28, 149), Size = new Size(450, 11), Style = ProgressBarStyle.Marquee };
            close = new Button { Text = "Fechar", Location = new Point(393, 178), Size = new Size(85, 32), Visible = false };
            close.Click += delegate { Close(); };
            Controls.AddRange(new Control[] { title, status, progress, close });
            Shown += async delegate { await OpenStudio(); };
            FormClosing += delegate(object sender, FormClosingEventArgs e) {
                if (working && e.CloseReason == CloseReason.UserClosing) e.Cancel = true;
            };
        }

        private async Task OpenStudio()
        {
            working = true;
            try
            {
                Uri url = await GetStudioUrl();
                if (url == null)
                {
                    Directory.CreateDirectory(cache);
                    if (!File.Exists(Path.Combine(cache, "estudio-preparado")) ||
                        !File.Exists(Path.Combine(folder, ".venv", "Scripts", "python.exe")))
                    {
                        status.Text = "A instalar o Python e a obter os modelos públicos. A primeira abertura precisa de Internet e pode demorar vários minutos.";
                        using (var preparation = StartScript("Setup-Estudio.ps1", "instalacao.log"))
                        {
                            await Task.Run(delegate { preparation.WaitForExit(); });
                            if (preparation.ExitCode != 0) throw new InvalidOperationException("A instalação terminou com um erro. Consulta o registo em " + cache);
                        }
                    }

                    status.Text = "A carregar o estúdio neste computador…";
                    File.Delete(readyFile);
                    using (var server = StartScript("Start-TripoSR.ps1", null))
                    {
                        var deadline = Stopwatch.StartNew();
                        while ((url = await GetStudioUrl()) == null)
                        {
                            if (server.HasExited || deadline.Elapsed > TimeSpan.FromMinutes(3))
                                throw new InvalidOperationException("O estúdio não abriu. Consulta o registo em " + cache);
                            await Task.Delay(750);
                        }
                    }
                }

                Process.Start(new ProcessStartInfo(url.AbsoluteUri) { UseShellExecute = true });
                working = false;
                Close();
            }
            catch (Exception error)
            {
                working = false;
                progress.Visible = false;
                status.Text = error.Message;
                close.Visible = true;
            }
        }

        private Process StartScript(string filename, string logName)
        {
            bool capture = logName != null;
            var options = new ProcessStartInfo {
                FileName = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System),
                    "WindowsPowerShell", "v1.0", "powershell.exe"),
                Arguments = "-NoProfile -ExecutionPolicy RemoteSigned -File \"" + Path.Combine(folder, filename) + "\"",
                WorkingDirectory = folder,
                UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = capture, RedirectStandardError = capture
            };
            options.EnvironmentVariables["PATH"] = Path.Combine(folder, "dependencias") + ";" + options.EnvironmentVariables["PATH"];
            options.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
            if (!capture)
            {
                options.Arguments += " -LogDirectory \"" + cache + "\" -Port 0 -ReadyFile \"" + readyFile + "\"";
                return Process.Start(options);
            }
            var process = new Process { StartInfo = options };
            string path = Path.Combine(cache, logName);
            File.WriteAllText(path, String.Empty, Encoding.UTF8);
            var logLock = new object();
            DataReceivedEventHandler write = delegate(object sender, DataReceivedEventArgs entry) {
                if (entry.Data == null) return;
                lock (logLock) File.AppendAllText(path, entry.Data + Environment.NewLine, Encoding.UTF8);
            };
            process.OutputDataReceived += write;
            process.ErrorDataReceived += write;
            process.Start();
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            return process;
        }

        private Task<Uri> GetStudioUrl()
        {
            return Task.Run(delegate {
                try
                {
                    if (!File.Exists(readyFile)) return null;
                    Uri url;
                    if (!Uri.TryCreate(File.ReadAllText(readyFile).Trim(), UriKind.Absolute, out url) ||
                        url.Scheme != Uri.UriSchemeHttp || url.Host != "127.0.0.1" ||
                        url.AbsolutePath != "/" || url.UserInfo.Length != 0 ||
                        url.Query.Length != 0 || url.Fragment.Length != 0)
                        return null;

                    var request = (HttpWebRequest)WebRequest.Create(new Uri(url, "config"));
                    request.Proxy = null;
                    request.AllowAutoRedirect = false;
                    request.Timeout = 1200;
                    request.ReadWriteTimeout = 1200;
                    using (var response = request.GetResponse())
                    using (var reader = new StreamReader(response.GetResponseStream()))
                    {
                        return Regex.IsMatch(reader.ReadToEnd(), @"""title""\s*:\s*""Retratos 3D[^""]*Memorlace""") ? url : null;
                    }
                }
                catch (WebException) { return null; }
                catch (IOException) { return null; }
            });
        }
    }
}
