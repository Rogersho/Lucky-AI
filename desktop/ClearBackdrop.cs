using Microsoft.UI.Composition;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Media;

namespace LuckyAI;

/// <summary>A window background with nothing in it. WinUI has no built-in setting for this.</summary>
public sealed partial class ClearBackdrop : SystemBackdrop
{
    private static Windows.UI.Composition.Compositor? compositor;

    protected override void OnTargetConnected(ICompositionSupportsSystemBackdrop target, XamlRoot root)
    {
        base.OnTargetConnected(target, root);
        if (compositor is null)
        {
            // The compositor needs a system dispatcher queue on this thread.
            if (Windows.System.DispatcherQueue.GetForCurrentThread() is null)
                Native.CreateDispatcherQueueController(new() { Size = 12, Thread = 2, Apartment = 2 }, out _);
            compositor = new();
        }
        target.SystemBackdrop = compositor.CreateColorBrush(Windows.UI.Color.FromArgb(0, 0, 0, 0));
    }

    protected override void OnTargetDisconnected(ICompositionSupportsSystemBackdrop target)
    {
        base.OnTargetDisconnected(target);
        target.SystemBackdrop = null;
    }
}
