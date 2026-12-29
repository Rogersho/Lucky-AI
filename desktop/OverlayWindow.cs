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
    private readonly DispatcherQueueTimer hide, hideKeys;
    private DisplayArea area;
    private bool shown;

    public OverlayWindow()
    {
        Title = "Lucky AI signs";
        area = DisplayArea.Primary;
        label = Plate(labelText);
        pill = Plate(pillText);
        pill.HorizontalAlignment = HorizontalAlignment.Center;
        pill.VerticalAlignment = VerticalAlignment.Top;
        pill.Margin = new(0, 40, 0, 0);
        canvas.Children.Add(outline);
        canvas.Children.Add(pulse);
        canvas.Children.Add(label);
        root.Children.Add(border);
        root.Children.Add(canvas);
        root.Children.Add(keys);
        root.Children.Add(pill);
        Content = root;
        SetExStyle(Native.Transparent, true);
        hide = Timer(HideTarget);
        hideKeys = Timer(() => keys.Children.Clear());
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
        border.BorderBrush = outline.BorderBrush = label.BorderBrush = pill.BorderBrush = pulse.Stroke = brush;
    }

    /// <summary>The border is on the screen exactly while Lucky AI has the mouse.</summary>
    public void Show(bool on, bool withBorder, string state)
    {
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

    private void HideTarget() => outline.Visibility = label.Visibility = pulse.Visibility = Visibility.Collapsed;

    public void Cue(JsonObject cue)
    {
        if (!shown) return;
        switch (cue.Str("cue"))
        {
            case "click":
                var r = (cue["rect"] as JsonArray)!.Select(x => (double)x!).ToArray();
                Target(r[0], r[1], r[2], r[3], cue.Str("label"));
                break;
            case "pulse":
                var (x, y) = Place(cue.Num("x"), cue.Num("y"));
                Canvas.SetLeft(pulse, x - 22);
                Canvas.SetTop(pulse, y - 22);
                pulse.Visibility = Visibility.Visible;
                Restart(hide, 350);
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
