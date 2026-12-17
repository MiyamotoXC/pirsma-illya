using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

internal partial class Pet {
    bool autoMute = true;
    DateTime lastFocusCheck;
    bool cachedAutoMute;

    static readonly int selfProcessId = Process.GetCurrentProcess().Id;

    static bool IsIgnoredAutoMuteProcess(int pid) {
        if (pid <= 0 || pid == selfProcessId) return true;
        try {
            using (var proc = Process.GetProcessById(pid)) {
                string name = (proc.ProcessName ?? "").ToLowerInvariant();
                // Wallpaper Engine should never mute the desktop pet.
                if (name == "wallpaper32" || name == "wallpaper64" || name == "ui32" ||
                    name == "webwallpaper32" || name == "wallpaperengine") return true;
            }
        } catch (Exception) {
            return true;
        }
        return false;
    }

    bool ShouldAutoMuteVoice() {
        if (!autoMute || !production) return false;
        DateTime now = DateTime.UtcNow;
        if ((now - lastFocusCheck).TotalMilliseconds < 350) return cachedAutoMute;
        lastFocusCheck = now;
        cachedAutoMute = OtherAppFullscreen() || OtherAppPlayingAudio();
        return cachedAutoMute;
    }

    void PollAutoMute(DateTime now) {
        if (!autoMute || !production || speakingActor == null) return;
        if ((now - lastFocusCheck).TotalMilliseconds < 800) return;
        if (ShouldAutoMuteVoice()) StopVoice();
    }

    [StructLayout(LayoutKind.Sequential)]
    struct WinRect { public int Left, Top, Right, Bottom; }

    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hWnd, out WinRect rect);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

    static bool OtherAppFullscreen() {
        try {
            IntPtr hwnd = GetForegroundWindow();
            if (hwnd == IntPtr.Zero || IsIconic(hwnd)) return false;
            var cls = new StringBuilder(64);
            GetClassName(hwnd, cls, cls.Capacity);
            string cname = cls.ToString();
            if (cname == "Progman" || cname == "WorkerW" || cname == "Shell_TrayWnd" || cname == "Shell_SecondaryTrayWnd")
                return false;
            uint pid;
            GetWindowThreadProcessId(hwnd, out pid);
            if (IsIgnoredAutoMuteProcess((int)pid)) return false;
            WinRect r;
            if (!GetWindowRect(hwnd, out r)) return false;
            var bounds = System.Windows.Forms.Screen.FromHandle(hwnd).Bounds;
            return r.Left <= bounds.Left + 2 && r.Top <= bounds.Top + 2 &&
                   r.Right >= bounds.Right - 2 && r.Bottom >= bounds.Bottom - 2;
        } catch (Exception) {
            return false;
        }
    }

    // Minimal WASAPI COM interop to detect active audio output from other applications.
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
    class MMDeviceEnumeratorComObject { }

    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDeviceEnumerator {
        int NotImpl1();
        [PreserveSig] int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppDevice);
    }

    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDevice {
        [PreserveSig] int Activate(ref Guid iid, int dwClsCtx, IntPtr pActivationParams, [MarshalAs(UnmanagedType.IUnknown)] out object ppInterface);
    }

    [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioSessionManager2 {
        int NotImpl1();
        int NotImpl2();
        [PreserveSig] int GetSessionEnumerator(out IAudioSessionEnumerator sessionEnum);
    }

    [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioSessionEnumerator {
        [PreserveSig] int GetCount(out int sessionCount);
        [PreserveSig] int GetSession(int sessionCount, out IAudioSessionControl2 session);
    }

    [ComImport, Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioSessionControl2 {
        [PreserveSig] int GetState(out int state);
        [PreserveSig] int GetDisplayName([MarshalAs(UnmanagedType.LPWStr)] out string name);
        int SetDisplayName();
        int GetIconPath();
        int SetIconPath();
        int GetGroupingParam();
        int SetGroupingParam();
        int RegisterAudioSessionNotification();
        int UnregisterAudioSessionNotification();
        [PreserveSig] int GetSessionIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string retVal);
        [PreserveSig] int GetSessionInstanceIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string retVal);
        [PreserveSig] int GetProcessId(out uint retVal);
        [PreserveSig] int IsSystemSoundsSession();
        int SetDuckingPreference();
    }

    [ComImport, Guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioMeterInformation {
        [PreserveSig] int GetPeakValue(out float pfPeak);
    }

    static bool OtherAppPlayingAudio() {
        IMMDeviceEnumerator enumerator = null;
        IMMDevice device = null;
        IAudioSessionManager2 manager = null;
        IAudioSessionEnumerator sessions = null;
        try {
            enumerator = (IMMDeviceEnumerator)new MMDeviceEnumeratorComObject();
            if (enumerator.GetDefaultAudioEndpoint(0, 1, out device) != 0 || device == null) return false;
            Guid iid = typeof(IAudioSessionManager2).GUID;
            object mgrObj;
            if (device.Activate(ref iid, 23, IntPtr.Zero, out mgrObj) != 0 || mgrObj == null) return false;
            manager = (IAudioSessionManager2)mgrObj;
            if (manager.GetSessionEnumerator(out sessions) != 0 || sessions == null) return false;
            int count;
            if (sessions.GetCount(out count) != 0) return false;
            for (int i = 0; i < count; i++) {
                IAudioSessionControl2 ctl = null;
                try {
                    if (sessions.GetSession(i, out ctl) != 0 || ctl == null) continue;
                    int state;
                    if (ctl.GetState(out state) != 0 || state != 1) continue; // 1 = AudioSessionStateActive
                    if (ctl.IsSystemSoundsSession() == 0) continue;
                    uint pid;
                    if (ctl.GetProcessId(out pid) != 0 || IsIgnoredAutoMuteProcess((int)pid)) continue;
                    var meter = ctl as IAudioMeterInformation;
                    if (meter != null) {
                        float peak;
                        if (meter.GetPeakValue(out peak) == 0 && peak > 0.005f) return true;
                    }
                } finally {
                    if (ctl != null) Marshal.ReleaseComObject(ctl);
                }
            }
            return false;
        } catch (Exception) {
            return false;
        } finally {
            if (sessions != null) Marshal.ReleaseComObject(sessions);
            if (manager != null) Marshal.ReleaseComObject(manager);
            if (device != null) Marshal.ReleaseComObject(device);
            if (enumerator != null) Marshal.ReleaseComObject(enumerator);
        }
    }
}
