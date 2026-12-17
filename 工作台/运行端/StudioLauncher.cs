using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class StudioLauncher {
    static string FindPythonw(string projectRoot) {
        string[] candidates = {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "miniconda3", "pythonw.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "anaconda3", "pythonw.exe"),
            Path.Combine(projectRoot, ".runtime", "Scripts", "pythonw.exe"),
            Path.Combine(projectRoot, ".runtime", "Scripts", "python.exe"),
        };
        foreach (string c in candidates) {
            if (File.Exists(c)) return c;
        }
        return "pythonw.exe";
    }

    [STAThread]
    static int Main(string[] args) {
        Application.EnableVisualStyles();
        string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
        string script = Path.Combine(baseDir, "工作台", "studio", "main.py");
        string projectRoot = baseDir;
        if (!File.Exists(script)) {
            string parent = Path.GetFullPath(Path.Combine(baseDir, ".."));
            string alt = Path.Combine(parent, "工作台", "studio", "main.py");
            if (File.Exists(alt)) {
                script = alt;
                projectRoot = parent;
            }
        }
        if (!File.Exists(script)) {
            MessageBox.Show("未找到工作台入口文件：\n" + script, "星光工房", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }

        string py = FindPythonw(projectRoot);
        string extraArgs = args.Length > 0 ? " " + string.Join(" ", args) : "";
        var info = new ProcessStartInfo {
            FileName = py,
            Arguments = "\"" + script + "\"" + extraArgs,
            WorkingDirectory = projectRoot,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardError = true,
        };
        try {
            using (var proc = Process.Start(info)) {
                if (proc == null) return 1;
                // Wait briefly to catch immediate startup errors; otherwise exit launcher cleanly.
                if (proc.WaitForExit(1500) && proc.ExitCode != 0) {
                    string err = proc.StandardError.ReadToEnd().Trim();
                    MessageBox.Show(
                        "星光工房启动失败（退出码 " + proc.ExitCode + "）：\n\n" + (err.Length > 600 ? err.Substring(err.Length - 600) : err),
                        "星光工房",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error
                    );
                    return proc.ExitCode;
                }
            }
            return 0;
        } catch (Exception ex) {
            MessageBox.Show("无法启动星光工房，请确认本机已安装 Python：\n\n" + ex.Message, "星光工房", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
