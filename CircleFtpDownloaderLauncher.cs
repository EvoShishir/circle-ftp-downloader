using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class CircleFtpDownloaderLauncher
{
    private const string ScriptName = "circle-ftp-downloader.py";
    private const string BundledPythonw =
        @"C:\Users\EvoSHiSHiR\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\pythonw.exe";

    [STAThread]
    private static void Main()
    {
        string appDirectory = AppDomain.CurrentDomain.BaseDirectory;
        string scriptPath = Path.Combine(appDirectory, ScriptName);

        if (!File.Exists(scriptPath))
        {
            MessageBox.Show(
                string.Format("Could not find {0} next to this launcher.", ScriptName),
                "Circle FTP Downloader",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return;
        }

        string pythonwPath = ResolvePythonwPath(appDirectory);
        if (pythonwPath == null)
        {
            MessageBox.Show(
                "Could not find pythonw.exe. Install Python or keep the Codex bundled Python runtime available.",
                "Circle FTP Downloader",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return;
        }

        try
        {
            ProcessStartInfo startInfo = new ProcessStartInfo
            {
                FileName = pythonwPath,
                Arguments = "\"" + scriptPath + "\"",
                WorkingDirectory = appDirectory,
                UseShellExecute = false,
                CreateNoWindow = true
            };

            Process.Start(startInfo);
        }
        catch (Exception ex)
        {
            MessageBox.Show(
                "Failed to start downloader:\n" + ex.Message,
                "Circle FTP Downloader",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
        }
    }

    private static string ResolvePythonwPath(string appDirectory)
    {
        string localPythonw = Path.Combine(appDirectory, "pythonw.exe");
        if (File.Exists(localPythonw))
        {
            return localPythonw;
        }

        if (File.Exists(BundledPythonw))
        {
            return BundledPythonw;
        }

        string pathValue = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (string pathEntry in pathValue.Split(Path.PathSeparator))
        {
            if (string.IsNullOrWhiteSpace(pathEntry))
            {
                continue;
            }

            string candidate = Path.Combine(pathEntry.Trim(), "pythonw.exe");
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }

        return null;
    }
}
