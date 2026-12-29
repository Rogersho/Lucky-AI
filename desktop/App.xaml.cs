using Microsoft.UI.Xaml;

namespace LuckyAI;

public partial class App : Application
{
    private static Mutex? only;
    private FloatWindow? window;

    public App() => InitializeComponent();

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        only = new Mutex(true, "Local\\LuckyAI-desktop" + Environment.GetEnvironmentVariable("LUCKY_AI_SERVER")?.Replace(':', '-'), out bool first);
        if (!first) { Exit(); return; }
        var server = new Server();
        window = new FloatWindow(server);
        window.AppWindow.Show(false);
        server.Start(() => window.Handle);
        // Opens one page directly, used by the checks that photograph every page.
        if (Environment.GetEnvironmentVariable("LUCKY_AI_PAGE") is { Length: > 0 } page) window.OpenDashboard(page);
    }
}
