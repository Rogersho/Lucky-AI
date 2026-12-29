using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;

namespace LuckyAI;

/// <summary>A window with nothing behind its content: no frame, no shadow, no black. Always on top and hidden from
/// screenshots, so the AI never sees Lucky AI's own signs.</summary>
public abstract partial class ClearWindow : Window
{
    protected readonly nint hwnd;
    private readonly Native.SubclassProc subclass;  // kept here so it is not collected while Windows uses it
    protected double Scale => Native.GetDpiForWindow(hwnd) / 96.0;
    public long Handle => hwnd;

    protected ClearWindow()
    {
        hwnd = WinRT.Interop.WindowNative.GetWindowHandle(this);
        SystemBackdrop = new ClearBackdrop();
        var presenter = (OverlappedPresenter)AppWindow.Presenter;
        presenter.SetBorderAndTitleBar(false, false);
        presenter.IsResizable = presenter.IsMaximizable = presenter.IsMinimizable = false;
        presenter.IsAlwaysOnTop = true;
        AppWindow.IsShownInSwitchers = false;
        subclass = Message;
        Native.SetWindowSubclass(hwnd, subclass, 1, 0);
        RemoveFrame();
        SetExStyle(Native.ToolWindow | Native.NoActivate | Native.Layered, true);
        // Left out only by the automatic check, which has to photograph the windows.
        if (Environment.GetEnvironmentVariable("LUCKY_AI_VISIBLE_TEST") != "1") Native.SetWindowDisplayAffinity(hwnd, 0x11);
    }

    private void RemoveFrame()
    {
        Native.SetLong(hwnd, Native.Style, Native.GetLong(hwnd, Native.Style) & ~(nint)Native.Frame);
        uint none = 0xFFFFFFFE, square = 1;
        Native.DwmSetWindowAttribute(hwnd, 34, ref none, 4);    // no coloured outline
        Native.DwmSetWindowAttribute(hwnd, 33, ref square, 4);  // no rounded corners or their shadow
        var margins = new Native.Margins();
        Native.DwmExtendFrameIntoClientArea(hwnd, ref margins);
        // An empty blur region makes Windows respect the transparency of the whole window.
        var blur = new Native.BlurBehind { Flags = 3, Enable = 1, Region = Native.CreateRectRgn(-2, -2, -1, -1) };
        Native.DwmEnableBlurBehindWindow(hwnd, ref blur);
        Native.DeleteObject(blur.Region);
        Native.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x37);  // apply the new frame, change nothing else
    }

    private nint Message(nint window, uint message, nint w, nint l, nuint id, nuint data)
    {
        if (message == 0x14)  // erase background: black with no opacity, so nothing shows
        {
            Native.GetClientRect(window, out var rect);
            Native.FillRect(w, ref rect, Native.GetStockObject(4));
            return 1;
        }
        return Native.DefSubclassProc(window, message, w, l);
    }

    protected void SetExStyle(long bits, bool on)
    {
        nint old = Native.GetLong(hwnd, Native.ExStyle), now = on ? old | (nint)bits : old & ~(nint)bits;
        if (now != old) Native.SetLong(hwnd, Native.ExStyle, now);
    }
}
