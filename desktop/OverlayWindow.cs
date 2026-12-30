using System.Text.Json.Nodes;
using Microsoft.UI.Dispatching;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Shapes;

namespace LuckyAI;

/// <summary>Shows what Lucky AI does: a coloured border, the next click, pressed keys and the countdown. Clicks go through.</summary>
public sealed partial class OverlayWindow : ClearWindow
{
    private readonly Grid root = new() { RequestedTheme = ElementTheme.Dark };
    private readonly Border border = new() { BorderThickness = new(4), CornerRadius = new(10) };
    private readonly Canvas canvas = new();
    private readonly Border outline = new() { BorderThickness = new(3), CornerRadius = new(8), Visibility = Visibility.Collapsed };
    private readonly Border label, pill;
    private readonly TextBlock labelText = Ui.Text("", 13, true, 1, 1), pillText = Ui.Text("", 15, true, 1, 1);
    private readonly StackPanel keys = new() { Orientation = Orientation.Horizontal, Spacing = 8, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Bottom, Margin = new(0, 0, 0, 90) };
    private readonly Ellipse pulse = new() { Width = 44, Height = 44, StrokeThickness = 5, Visibility = Visibility.Collapsed };
    private readonly DispatcherQueueTimer hide, hideKeys, follow;
    private readonly Ellipse halo = new() { Width = 54, Height = 54, StrokeThickness = 4, Fill = Ui.Brush(0x3322D3EE), Visibility = Visibility.Collapsed };
    private readonly Border tag;  // what it is doing now, next to the mouse
    private readonly TextBlock tagText = Ui.Text("", 13, true, 1, 1);
    private Native.Point last;
    private long clicked;
    private DisplayArea area;
    private bool shown;

    public OverlayWindow()
    {
        Title = "Lucky AI signs";
        area = DisplayArea.Primary;
        label = Plate(labelText);
        pill = Plate(pillText);
        tag = Plate(tagText);
        tag.MaxWidth = 380;
        pill.HorizontalAlignment = HorizontalAlignment.Center;
        pill.VerticalAlignment = VerticalAlignment.Top;
        pill.Margin = new(0, 40, 0, 0);
        canvas.Children.Add(outline);
        canvas.Children.Add(halo);
        canvas.Children.Add(pulse);
        canvas.Children.Add(tag);
        canvas.Children.Add(label);
        root.Children.Add(border);
        root.Children.Add(canvas);
        root.Children.Add(keys);
        root.Children.Add(pill);
        Content = root;
        SetExStyle(Native.Transparent, true);
        hide = Timer(HideTarget);
        hideKeys = Timer(() => keys.Children.Clear());
        follow = DispatcherQueue.CreateTimer();
        follow.Interval = TimeSpan.FromMilliseconds(30);
        follow.Tick += (_, _) => Follow();
        SetColor("working");
    }

    private DispatcherQueueTimer Timer(Action done)
    {
        var timer = DispatcherQueue.CreateTimer();
        timer.IsRepeating = false;
        timer.Tick += (_, _) => done();
        return timer;
    }

    private static Border Plate(UIElement child) => new()
    {
        Child = child, Padding = new(12, 6, 12, 7), CornerRadius = new(8), Background = Ui.Brush(0xF5081230), BorderThickness = new(1), Visibility = Visibility.Collapsed,
    };

    private void SetColor(string state)
    {
        var brush = new SolidColorBrush(Ui.StateColor(state));
        border.BorderBrush = outline.BorderBrush = label.BorderBrush = pill.BorderBrush = tag.BorderBrush = pulse.Stroke = halo.Stroke = brush;
    }

    /// <summary>The border is on the screen exactly while Lucky AI has the mouse.</summary>
    public void Show(bool on, bool withBorder, string state, string doing)
    {
        if (tagText.Text != doing) { tagText.Text = doing; last = default; }
        bool pointing = on && state != "needs";
        halo.Visibility = pointing ? Visibility.Visible : Visibility.Collapsed;
        if (!pointing) tag.Visibility = Visibility.Collapsed;
        if (pointing && !follow.IsRunning) { last = default; follow.Start(); }
        else if (!pointing && follow.IsRunning) follow.Stop();
        border.Visibility = withBorder ? Visibility.Visible : Visibility.Collapsed;
        SetColor(state);
        if (on == shown) return;
        shown = on;
        if (on)
        {
            Cover(area);
            AppWindow.Show(false);
        }
        else
        {
            HideTarget();
            keys.Children.Clear();
            pill.Visibility = Visibility.Collapsed;
            AppWindow.Hide();
        }
    }

    private void Cover(DisplayArea screen)
    {
        area = screen;
        var r = screen.OuterBounds;
        AppWindow.MoveAndResize(new(r.X, r.Y, r.Width, r.Height));
    }

    private void HideTarget()
    {
        outline.Visibility = label.Visibility = Visibility.Collapsed;
        last = default;  // the text next to the mouse comes back
    }

    /// <summary>A bright ring stays around the mouse, with the step next to it. A click sends out a wave.</summary>
    private void Follow()
    {
        long since = Environment.TickCount64 - clicked;
        if (since < 600)
        {
            double wide = 40 + since / 600.0 * 90, x = Canvas.GetLeft(pulse) + pulse.Width / 2, y = Canvas.GetTop(pulse) + pulse.Height / 2;
            pulse.Width = pulse.Height = wide;
            pulse.Opacity = 1 - since / 600.0;
            Canvas.SetLeft(pulse, x - wide / 2);
            Canvas.SetTop(pulse, y - wide / 2);
        }
        else if (pulse.Visibility == Visibility.Visible) pulse.Visibility = Visibility.Collapsed;
        Native.GetCursorPos(out var p);
        if (p.X == last.X && p.Y == last.Y) return;
        last = p;
        var (cx, cy) = Place(p.X, p.Y);
        Canvas.SetLeft(halo, cx - 27);
        Canvas.SetTop(halo, cy - 27);
        bool room = label.Visibility == Visibility.Collapsed && tagText.Text != "";
        tag.Visibility = room ? Visibility.Visible : Visibility.Collapsed;
        if (!room) return;
        tag.Measure(new(380, 60));
        double width = area.OuterBounds.Width / Scale, height = area.OuterBounds.Height / Scale;
        Canvas.SetLeft(tag, cx + 34 + tag.DesiredSize.Width < width ? cx + 34 : cx - 34 - tag.DesiredSize.Width);
        Canvas.SetTop(tag, Math.Clamp(cy - 17, 8, height - 44));
    }

    public void Cue(JsonObject cue)
    {
        if (!shown) return;
        switch (cue.Str("cue"))
        {
            case "click":
                if (cue["rect"] is JsonArray arr && arr.Count >= 4)
                {
                    var r = arr.Select(x => x?.GetValue<double>() ?? 0).ToArray();
                    Target(r[0], r[1], r[2], r[3], cue.Str("label"));
                }
                break;
            case "pulse":
                var (x, y) = Place(cue.Num("x"), cue.Num("y"));
                pulse.Width = pulse.Height = 40;
                Canvas.SetLeft(pulse, x - 20);
                Canvas.SetTop(pulse, y - 20);
                pulse.Opacity = 1;
                pulse.Visibility = Visibility.Visible;
                clicked = Environment.TickCount64;
                Restart(hide, 900);
                break;
            case "typing":
                Keys(["Typing", cue.Str("text")], 1500);
                break;
            case "keys":
                Keys(cue.Texts("keys"), 1300);
                break;
            case "countdown":
                pill.Visibility = cue.Int("seconds") > 0 ? Visibility.Visible : Visibility.Collapsed;
                pillText.Text = $"{cue.Str("text")} in {cue.Int("seconds")}.  {cue.Str("stop")} stops it";
                break;
        }
    }

    private static void Restart(DispatcherQueueTimer timer, int milliseconds)
    {
        timer.Stop();
        timer.Interval = TimeSpan.FromMilliseconds(milliseconds);
        timer.Start();
    }

    private (double, double) Place(double x, double y) => ((x - area.OuterBounds.X) / Scale, (y - area.OuterBounds.Y) / Scale);

    private void Target(double left, double top, double right, double bottom, string text)
    {
        var screen = DisplayArea.GetFromPoint(new((int)left, (int)top), DisplayAreaFallback.Nearest);
        if (screen.DisplayId.Value != area.DisplayId.Value) Cover(screen);
        var (x, y) = Place(left, top);
        Canvas.SetLeft(outline, x - 5);
        Canvas.SetTop(outline, y - 5);
        outline.Width = (right - left) / Scale + 10;
        outline.Height = (bottom - top) / Scale + 10;
        outline.Visibility = Visibility.Visible;
        labelText.Text = text;
        label.Visibility = Visibility.Visible;
        tag.Visibility = Visibility.Collapsed;
        label.Measure(new(500, 60));
        double width = area.OuterBounds.Width / Scale, under = y + outline.Height + 4;
        Canvas.SetLeft(label, Math.Clamp(x - 5, 8, Math.Max(8, width - label.DesiredSize.Width - 8)));
        Canvas.SetTop(label, under + 44 < area.OuterBounds.Height / Scale ? under : y - 46);
        Restart(hide, 2500);
    }

    private void Keys(List<string> names, int milliseconds)
    {
        keys.Children.Clear();
        foreach (var name in names)
        {
            var plate = Plate(Ui.Text(name, 16, true, 1, 1));
            plate.BorderBrush = border.BorderBrush;
            plate.MaxWidth = 700;
            plate.Visibility = Visibility.Visible;
            keys.Children.Add(plate);
        }
        Restart(hideKeys, milliseconds);
    }
}
