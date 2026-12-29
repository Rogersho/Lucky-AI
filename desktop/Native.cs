using System.Runtime.InteropServices;

namespace LuckyAI;

internal static class Native
{
    public const int Style = -16, ExStyle = -20;
    public const long Transparent = 0x20, ToolWindow = 0x80, Layered = 0x80000, NoActivate = 0x08000000;
    public const uint Frame = 0x00C00000 | 0x00040000 | 0x00080000;  // caption, resize border, system menu

    [StructLayout(LayoutKind.Sequential)] public struct Point { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)] public struct Margins { public int Left, Right, Top, Bottom; }
    [StructLayout(LayoutKind.Sequential)] public struct BlurBehind { public uint Flags; public int Enable; public nint Region; public int Maximized; }
    [StructLayout(LayoutKind.Sequential)] public struct QueueOptions { public int Size, Thread, Apartment; }
    public delegate nint SubclassProc(nint hwnd, uint message, nint w, nint l, nuint id, nuint data);

    [DllImport("user32.dll", EntryPoint = "GetWindowLongPtrW")] public static extern nint GetLong(nint hwnd, int index);
    [DllImport("user32.dll", EntryPoint = "SetWindowLongPtrW")] public static extern nint SetLong(nint hwnd, int index, nint value);
    [DllImport("user32.dll")] public static extern bool SetWindowPos(nint hwnd, nint after, int x, int y, int w, int h, uint flags);
    [DllImport("user32.dll")] public static extern bool GetCursorPos(out Point point);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(nint hwnd, out Rect rect);
    [DllImport("user32.dll", EntryPoint = "FindWindowW", CharSet = CharSet.Unicode)] static extern nint FindWindow(string name, string? title);
    /// <summary>The height a taskbar at the bottom takes, also one that hides itself and is not in the work area.</summary>
    public static int HiddenTaskbar(int workBottom, int screenBottom) =>
        workBottom == screenBottom && GetWindowRect(FindWindow("Shell_TrayWnd", null), out var r) && r.Right - r.Left > r.Bottom - r.Top
            && r.Bottom >= screenBottom ? r.Bottom - r.Top : 0;
    [DllImport("user32.dll")] public static extern bool GetClientRect(nint hwnd, out Rect rect);
    [DllImport("user32.dll")] public static extern uint GetDpiForWindow(nint hwnd);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(nint hwnd);
    [DllImport("user32.dll")] public static extern bool SetWindowDisplayAffinity(nint hwnd, uint affinity);
    [DllImport("user32.dll")] public static extern int FillRect(nint dc, ref Rect rect, nint brush);
    [DllImport("user32.dll")] public static extern nint GetForegroundWindow();
    [DllImport("gdi32.dll")] public static extern nint GetStockObject(int index);
    [DllImport("gdi32.dll")] public static extern nint CreateRectRgn(int l, int t, int r, int b);
    [DllImport("gdi32.dll")] public static extern bool DeleteObject(nint handle);
    [DllImport("dwmapi.dll")] public static extern int DwmSetWindowAttribute(nint hwnd, int attribute, ref uint value, int size);
    [DllImport("dwmapi.dll")] public static extern int DwmExtendFrameIntoClientArea(nint hwnd, ref Margins margins);
    [DllImport("dwmapi.dll")] public static extern int DwmEnableBlurBehindWindow(nint hwnd, ref BlurBehind blur);
    [DllImport("comctl32.dll")] public static extern bool SetWindowSubclass(nint hwnd, SubclassProc proc, nuint id, nuint data);
    [DllImport("comctl32.dll")] public static extern nint DefSubclassProc(nint hwnd, uint message, nint w, nint l);
    [DllImport("CoreMessaging.dll")] public static extern int CreateDispatcherQueueController(QueueOptions options, out nint controller);
}
