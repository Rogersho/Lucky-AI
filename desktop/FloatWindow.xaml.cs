using Microsoft.UI.Dispatching;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media.Imaging;
using VirtualKey = Windows.System.VirtualKey;

namespace LuckyAI;

/// <summary>Lucky the cat and the ask bar, floating over every app. Round 0: only a test of the floating part.</summary>
public sealed partial class FloatWindow : Window
{
    private static readonly string[] States = ["ready", "thinking", "working", "needs-you", "paused", "finished", "problem"];
    private readonly nint hwnd;
    private readonly Native.SubclassProc subclass;  // kept here so it is not collected while Windows uses it
    private readonly DispatcherQueueTimer watch, breath;
    private readonly bool animated = new Windows.UI.ViewManagement.UISettings().AnimationsEnabled;
    private string state = "";
    private long breathStart;
    private bool open, pressed, dragged, solid = true;
    private Native.Point grab, origin;

    public FloatWindow()
    {
        InitializeComponent();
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

        double scale = Native.GetDpiForWindow(hwnd) / 96.0;
        var area = DisplayArea.GetFromWindowId(AppWindow.Id, DisplayAreaFallback.Primary).WorkArea;
        int width = (int)(500 * scale), height = (int)(72 * scale);
        AppWindow.MoveAndResize(new(area.X + area.Width - width - 40, area.Y + area.Height - height - 40, width, height));

        // Left out only by the automatic check, which has to photograph the cat.
        if (Environment.GetEnvironmentVariable("LUCKY_AI_VISIBLE_TEST") != "1")
            Native.SetWindowDisplayAffinity(hwnd, 0x11);

        // A timer, because WinUI's own animations redraw at full speed and used over twice the processor time.
        breath = DispatcherQueue.CreateTimer();
        breath.Tick += (_, _) => Breathe();
        SetState("ready");
        Activated += (_, e) => { if (e.WindowActivationState == WindowActivationState.Deactivated) SetOpen(false); };

        watch = DispatcherQueue.CreateTimer();
        watch.Interval = TimeSpan.FromMilliseconds(30);
        watch.Tick += (_, _) => UpdateClickThrough();
        watch.Start();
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

    private void SetExStyle(long bits, bool on)
    {
        nint old = Native.GetLong(hwnd, Native.ExStyle), now = on ? old | (nint)bits : old & ~(nint)bits;
        if (now != old) Native.SetLong(hwnd, Native.ExStyle, now);
    }

    /// <summary>Only the cat and the bar take clicks. Everywhere else belongs to the app behind.</summary>
    private void UpdateClickThrough()
    {
        if (pressed) return;
        Native.GetCursorPos(out var p);
        Native.GetWindowRect(hwnd, out var r);
        double scale = Native.GetDpiForWindow(hwnd) / 96.0, x = (p.X - r.Left) / scale, y = (p.Y - r.Top) / scale;
        bool cat = Math.Pow((x - 34) / 25, 2) + Math.Pow((y - 39) / 23, 2) <= 1;
        bool now = cat || (open && x is >= 14 and <= 488 && y is >= 13 and <= 59);
        if (now == solid) return;
        solid = now;
        SetExStyle(Native.Transparent, !now);
    }

    private void SetState(string next)
    {
        state = next;
        Face.Source = Picture(state);
        Glow.Source = Picture(state + "-glow");
        Glow.Opacity = state == "paused" ? 0.55 : 1;
        breath.Stop();
        if (!animated || state == "paused") return;
        breathStart = Environment.TickCount64;
        breath.Interval = TimeSpan.FromMilliseconds(50);
        breath.Start();
    }

    /// <summary>Loaded at the size it is shown, so it stays sharp when small.</summary>
    private static BitmapImage Picture(string name) =>
        new(new Uri($"ms-appx:///Assets/cat/{name}.png")) { DecodePixelType = DecodePixelType.Logical, DecodePixelWidth = 68 };

    /// <summary>The glow dims and returns. When the cat is only waiting it rests between breaths.</summary>
    private void Breathe()
    {
        const int Length = 3200, Rest = 7000;
        long t = Environment.TickCount64 - breathStart;
        if (t >= Length + Rest || (t >= Length && state != "ready"))
        {
            breathStart = Environment.TickCount64;
            t = 0;
        }
        Glow.Opacity = t >= Length ? 1 : 0.725 + 0.275 * Math.Cos(t * Math.Tau / Length);
        var next = TimeSpan.FromMilliseconds(t >= Length ? Rest : 50);
        if (next == breath.Interval) return;
        breath.Stop();  // a running timer keeps its old interval for one more turn
        breath.Interval = next;
        breath.Start();
    }

    private void SetOpen(bool on)
    {
        if (on == open) return;
        open = on;
        Bar.Visibility = on ? Visibility.Visible : Visibility.Collapsed;
        SetExStyle(Native.NoActivate, !on);  // only the open bar may take the keyboard
        if (!on) return;
        Native.SetForegroundWindow(hwnd);
        Ask.Focus(FocusState.Programmatic);
    }

    private void OnPressed(object sender, PointerRoutedEventArgs e)
    {
        var point = e.GetCurrentPoint(Root);
        if (!point.Properties.IsLeftButtonPressed) return;
        pressed = Cat.CapturePointer(e.Pointer);
        dragged = false;
        origin = new() { X = AppWindow.Position.X, Y = AppWindow.Position.Y };
        // Where the button went down, not where the mouse is by now, so the cat stays under the finger.
        double scale = Native.GetDpiForWindow(hwnd) / 96.0;
        grab = new() { X = origin.X + (int)Math.Round(point.Position.X * scale), Y = origin.Y + (int)Math.Round(point.Position.Y * scale) };
    }

    private void OnMoved(object sender, PointerRoutedEventArgs e) => Follow();

    private void Follow()
    {
        if (!pressed) return;
        Native.GetCursorPos(out var p);
        dragged |= Math.Abs(p.X - grab.X) + Math.Abs(p.Y - grab.Y) > 6;
        if (dragged) AppWindow.Move(new(origin.X + p.X - grab.X, origin.Y + p.Y - grab.Y));
    }

    private void OnReleased(object sender, PointerRoutedEventArgs e)
    {
        Follow();  // the last movement may not have been reported
        bool click = pressed && !dragged;
        Cat.ReleasePointerCapture(e.Pointer);
        if (click) SetOpen(!open);
    }

    private void OnCaptureLost(object sender, PointerRoutedEventArgs e) => pressed = false;

    private void OnMenu(object sender, RightTappedRoutedEventArgs e)
    {
        var menu = new MenuFlyout();
        foreach (var state in States)
        {
            var item = new MenuFlyoutItem { Text = "Face: " + state.Replace('-', ' ') };
            item.Click += (_, _) => SetState(state);
            menu.Items.Add(item);
        }
        var quit = new MenuFlyoutItem { Text = "Quit test" };
        quit.Click += (_, _) => Application.Current.Exit();
        menu.Items.Add(new MenuFlyoutSeparator());
        menu.Items.Add(quit);
        menu.ShowAt(Cat, e.GetPosition(Cat));
    }

    private void OnAskKey(object sender, KeyRoutedEventArgs e)
    {
        if (e.Key == VirtualKey.Enter) Send();
        else if (e.Key == VirtualKey.Escape) SetOpen(false);
    }

    private void OnSend(object sender, RoutedEventArgs e) => Send();

    private void Send()
    {
        Ask.Text = "";
        Ask.PlaceholderText = "This is only the floating test, not connected yet";
    }
}
