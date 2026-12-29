using Microsoft.UI.Text;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Windows.UI;

namespace LuckyAI;

/// <summary>Small building blocks, so every window has the same look.</summary>
internal static class Ui
{
    public static readonly FontFamily Sora = (FontFamily)Application.Current.Resources["Sora"];

    // Colour only has meaning. An icon or a word always says it too.
    public static Color StateColor(string state) => state switch
    {
        "thinking" => Hex(0xFFA78BFA), "working" => Hex(0xFF22D3EE), "needs" => Hex(0xFFF59E0B), "paused" or "queued" => Hex(0xFF94A3B8),
        "finished" => Hex(0xFF34D399), "problem" => Hex(0xFFF87171), _ => Hex(0xFF3C5796),
    };

    public static string StateWord(string state) => state switch
    {
        "thinking" => "Thinking", "working" => "Working", "needs" => "Needs you", "paused" => "Paused", "queued" => "Up next",
        "finished" => "Finished", "problem" => "Not finished", _ => "Ready",
    };

    public static Color Hex(uint argb) => Color.FromArgb((byte)(argb >> 24), (byte)(argb >> 16), (byte)(argb >> 8), (byte)argb);
    public static SolidColorBrush Brush(uint argb) => new(Hex(argb));

    public static TextBlock Text(string text, double size = 13, bool bold = false, double opacity = 1, int lines = 0) => new()
    {
        Text = text, FontFamily = Sora, FontSize = size, Opacity = opacity, TextWrapping = lines == 1 ? TextWrapping.NoWrap : TextWrapping.Wrap,
        FontWeight = bold ? FontWeights.SemiBold : FontWeights.Normal, MaxLines = lines, TextTrimming = lines > 0 ? TextTrimming.CharacterEllipsis : TextTrimming.None,
        IsTextSelectionEnabled = lines == 0, VerticalAlignment = VerticalAlignment.Center,
    };

    public static FontIcon Icon(string glyph, double size = 15) => new() { Glyph = glyph, FontSize = size };

    public static Button IconButton(string glyph, string name, Action click, double size = 34)
    {
        var button = new Button
        {
            Content = Icon(glyph), Width = size, Height = size, Padding = new(0), CornerRadius = new(size / 2),
            Background = Brush(0), BorderThickness = new(0),
        };
        AutomationProperties.SetName(button, name);
        ToolTipService.SetToolTip(button, name);
        button.Click += (_, _) => click();
        return button;
    }

    public static Button Button(string text, Action click, bool main = false, string glyph = "")
    {
        object content = Text(text, 13, main, 1, 1);
        if (glyph != "") content = Row(8, Icon(glyph, 14), (UIElement)content);
        var button = new Button { Content = content, Padding = new(14, 7, 14, 8), CornerRadius = new(8) };
        if (main) button.Style = (Style)Application.Current.Resources["AccentButtonStyle"];
        AutomationProperties.SetName(button, text);
        button.Click += (_, _) => click();
        return button;
    }

    public static StackPanel Row(double space, params UIElement?[] items) => Stack(Orientation.Horizontal, space, items);
    public static StackPanel Column(double space, params UIElement?[] items) => Stack(Orientation.Vertical, space, items);

    private static StackPanel Stack(Orientation orientation, double space, UIElement?[] items)
    {
        var panel = new StackPanel { Orientation = orientation, Spacing = space };
        foreach (var item in items) if (item != null) panel.Children.Add(item);
        return panel;
    }

    /// <summary>Items side by side; the one at `wide` takes the free room.</summary>
    public static Grid Line(int wide, double space, params UIElement[] items)
    {
        var grid = new Grid { ColumnSpacing = space };
        for (int i = 0; i < items.Length; i++)
        {
            grid.ColumnDefinitions.Add(new() { Width = i == wide ? new(1, GridUnitType.Star) : GridLength.Auto });
            Grid.SetColumn((FrameworkElement)items[i], i);
            grid.Children.Add(items[i]);
        }
        return grid;
    }

    /// <summary>A round mark: a tick, a dot or an empty ring.</summary>
    public static FrameworkElement Mark(string state)
    {
        string glyph = state switch { "finished" => "\uEC61", "needs" => "\uE814", "problem" => "\uEB90", "working" or "thinking" => "\uECCA", _ => "\uEA3A" };
        return new FontIcon { Glyph = glyph, FontSize = 16, Foreground = new SolidColorBrush(StateColor(state == "" ? "queued" : state)) };
    }

    public static string Money(double cost, bool unknown = false) => (cost is > 0 and < 0.01 ? "under $0.01" : $"${cost:0.00}") + (unknown ? " + unknown" : "");
    public static string Time(double seconds) => seconds < 60 ? $"{seconds:0} s" : $"{(int)seconds / 60}:{(int)seconds % 60:00}";
}
