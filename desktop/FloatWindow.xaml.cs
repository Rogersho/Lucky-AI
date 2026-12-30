using System.Diagnostics;
using System.Text.Json.Nodes;
using Microsoft.UI.Dispatching;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using VirtualKey = Windows.System.VirtualKey;

namespace LuckyAI;

/// <summary>Lucky the cat and the ask bar, floating over every app.</summary>
public sealed partial class FloatWindow : ClearWindow
{
    private const int BarHeight = 72, PanelRoom = 430;
    private enum Show { Nothing, Chat, Search }

    private readonly Server server;
    private readonly OverlayWindow overlay = new();
    private readonly DispatcherQueueTimer watch, breath, calm;
    private readonly bool animated = new Windows.UI.ViewManagement.UISettings().AnimationsEnabled;
    private readonly List<UIElement> chat = [];
    private readonly List<(string Name, string Info, string Glyph, Action Run)> found = [];
    private string state = "", ended = "", pendingId = "";
    private long breathStart;
    private bool offered, open, pressed, dragged, solid = true, up;
    private double size = 1;
    private Show panel = Show.Nothing;
    private int changing, chosen = -1, shownTask;
    private Native.Point grab, origin;
    private DashboardWindow? dashboard;
    private JsonObject settings = [];
    private string recording = "";  // what the bar says while the user shows a job
    private readonly DispatcherQueueTimer clock;

    internal FloatWindow(Server server)
    {
        this.server = server;
        InitializeComponent();
        var display = DisplayArea.GetFromWindowId(AppWindow.Id, DisplayAreaFallback.Primary);
        var area = display.WorkArea;
        int width = (int)(500 * Scale), height = (int)(BarHeight * Scale);
        int bottom = area.Y + area.Height;
        bottom -= Native.HiddenTaskbar(bottom, display.OuterBounds.Y + display.OuterBounds.Height);
        AppWindow.MoveAndResize(new(area.X + area.Width - width - 40, bottom - height - 40, width, height));

        // A timer, because WinUI's own animations redraw at full speed and used over twice the processor time.
        breath = DispatcherQueue.CreateTimer();
        breath.Tick += (_, _) => Breathe();
        calm = DispatcherQueue.CreateTimer();
        calm.IsRepeating = false;
        calm.Tick += (_, _) => { ended = ""; Refresh(); };
        SetState("ready");
        Activated += (_, e) => { if (e.WindowActivationState == WindowActivationState.Deactivated) SetOpen(false); };
        Ask.AddHandler(UIElement.PointerPressedEvent, new PointerEventHandler((_, _) => SetOpen(true)), true);

        clock = DispatcherQueue.CreateTimer();
        clock.Interval = TimeSpan.FromSeconds(1);
        clock.Tick += (_, _) =>
        {
            Elapsed.Text = server.Main is { } task ? Ui.Time(Math.Floor(Server.Elapsed(task))) : "";
            if (server.Main.Num("until") > 0 && Environment.TickCount64 / 1000 % 5 == 0) Refresh();
        };
        watch = DispatcherQueue.CreateTimer();
        watch.Interval = TimeSpan.FromMilliseconds(30);
        watch.Tick += (_, _) => UpdateClickThrough();
        watch.Start();
        server.Event += OnEvent;
        server.Changed += Refresh;
    }

    internal async Task LoadSettings()
    {
        var (data, _) = await server.Get("config");
        settings = data?["settings"] as JsonObject ?? settings;
        double wanted = settings.Num("cat_size") is > 0 and var s ? s : 1;
        if (wanted != size)
        {
            size = wanted;
            Root.RenderTransform = new ScaleTransform { ScaleX = size, ScaleY = size };
            Layout(force: true);
        }
        Refresh();
    }

    // Where the window is and which parts of it are real
    /// <summary>Only the cat, the bar and the panel take clicks. Everywhere else belongs to the app behind.</summary>
    private void UpdateClickThrough()
    {
        if (pressed) return;
        Native.GetCursorPos(out var p);
        Native.GetWindowRect(hwnd, out var r);
        double scale = Scale * size, x = (p.X - r.Left) / scale, y = (p.Y - r.Top) / scale;
        double top = panel != Show.Nothing && up ? PanelRoom : 0, inBar = y - top;
        bool now = Math.Pow((x - 34) / 25, 2) + Math.Pow((inBar - 39) / 23, 2) <= 1
            || (Bar.Visibility == Visibility.Visible && x is >= 14 and <= 488 && inBar is >= 13 and <= 59);
        if (!now && panel != Show.Nothing && x is >= 14 and <= 488)
            now = up ? y <= PanelRoom - 4 && y >= PanelRoom - 4 - Panel.ActualHeight : inBar >= BarHeight + 4 && inBar <= BarHeight + 4 + Panel.ActualHeight;
        if (now == solid) return;
        solid = now;
        SetExStyle(Native.Transparent, !now);
    }

    private void Layout(bool force = false)
    {
        bool wanted = panel != Show.Nothing, has = Above.Height.Value + Below.Height.Value > 0;
        if (wanted == has && !force) return;
        var place = AppWindow.Position;
        double scale = Scale * size;
        int barTop = place.Y + (has && up ? (int)(PanelRoom * scale) : 0);
        var area = DisplayArea.GetFromWindowId(AppWindow.Id, DisplayAreaFallback.Nearest).WorkArea;
        if (wanted) up = barTop + (BarHeight + PanelRoom) * scale > area.Y + area.Height;
        Above.Height = new(wanted && up ? PanelRoom : 0);
        Below.Height = new(wanted && !up ? PanelRoom : 0);
        Grid.SetRow(Panel, up ? 0 : 2);
        Panel.VerticalAlignment = up ? VerticalAlignment.Bottom : VerticalAlignment.Top;
        Panel.Visibility = wanted ? Visibility.Visible : Visibility.Collapsed;
        int top = wanted && up ? barTop - (int)(PanelRoom * scale) : barTop;
        AppWindow.MoveAndResize(new(place.X, top, (int)(500 * scale), (int)((BarHeight + (wanted ? PanelRoom : 0)) * scale)));
    }

    // The cat
    private void SetState(string next)
    {
        if (state == next) return;
        state = next;
        string face = state switch { "needs" => "needs-you", "queued" => "thinking", _ => state };
        Face.Source = Picture(face);
        Glow.Source = Picture(face + "-glow");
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

    // What the bar shows
    private void Refresh()
    {
        var task = server.Main;
        string now = task?.Str("state") ?? (ended != "" ? ended : "ready");
        if (!server.Connected) recording = "";
        bool lesson = task == null && recording != "";
        SetState(lesson ? "working" : now);
        bool busy = task != null || lesson, asking = open && (!busy || changing != 0 || panel == Show.Search);
        WorkRow.Visibility = busy && !asking ? Visibility.Visible : Visibility.Collapsed;
        AskRow.Visibility = busy && !asking ? Visibility.Collapsed : Visibility.Visible;
        Bar.Visibility = open || busy ? Visibility.Visible : Visibility.Collapsed;
        Bar.BorderBrush = new SolidColorBrush(Ui.StateColor(now));
        int done = task.List("parts").Count(p => p.Bool("done")), all = task.List("parts").Count;
        Ring.Visibility = now == "working" && all > 1 ? Visibility.Visible : Visibility.Collapsed;
        Ring.Value = all > 0 ? 100.0 * done / all : 0;
        ChangeButton.Visibility = PauseButton.Visibility = lesson ? Visibility.Collapsed : Visibility.Visible;
        if (lesson) Status.Text = recording;
        if (task != null && !clock.IsRunning) clock.Start();
        else if (task == null && clock.IsRunning) clock.Stop();
        Elapsed.Text = task != null ? Ui.Time(Math.Floor(Server.Elapsed(task))) : "";
        if (task != null)
        {
            string note = task.Str("now") is { Length: > 0 } step ? step : task.Str("note"), app = task.Str("app"), word = now switch { "working" => "", _ => Ui.StateWord(now) + " · " };
            int others = server.Tasks.Count - 1;
            Status.Text = word + (all > 1 ? $"{Math.Min(done + 1, all)} of {all} · " : "") + (note != "" ? note : task.Str("title"))
                + (task.Num("until") > 0 ? $" · {Left(task.Num("until"))} left" : "") + (app != "" && now == "working" ? $" · {app}" : "") + (others > 0 ? $"  (+{others})" : "");
            ToolTipService.SetToolTip(Status, Status.Text);
            bool paused = now == "paused";
            PauseIcon.Glyph = paused ? "\uE768" : "\uE769";
            ToolTipService.SetToolTip(PauseButton, paused ? "Continue" : "Pause");
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(PauseButton, paused ? "Continue" : "Pause");
        }
        var holder = server.Tasks.Values.FirstOrDefault(t => t.Bool("screen"));
        overlay.Show(holder != null && holder.Str("state") is "working" or "thinking" or "needs", settings["border"] == null || settings.Bool("border"), holder.Str("state"), holder.Str("now") is { Length: > 0 } doing ? doing : holder != null ? "Thinking about the next step" : "");
        ShowPending(task?["pending"] as JsonObject);
        if (holder != null && shownTask != holder.Int("id"))
        {
            shownTask = holder.Int("id");
            dashboard?.StepAside();
            if (panel == Show.Chat && pendingId == "") SetPanel(Show.Nothing);
        }
    }

    private static string Left(double until)
    {
        double minutes = (until - DateTimeOffset.UtcNow.ToUnixTimeSeconds()) / 60;
        return minutes >= 90 ? $"{minutes / 60:0.#} hours" : minutes > 1 ? $"{Math.Ceiling(minutes)} min" : "less than 1 min";
    }

    /// <summary>The user showed the job. The steps are read by the AI, then the user reviews them.</summary>
    private async void EndLesson()
    {
        recording = "Reading your steps…";
        Refresh();
        var (data, error) = await server.Call(HttpMethod.Post, "record/stop");
        recording = "";
        Refresh();
        if (error != "" || data.Texts("steps").Count == 0)
        {
            Say(Bubble(Ui.Text(error != "" ? error : "Nothing was recorded, so there is nothing to save.")));
            SetPanel(Show.Chat);
            return;
        }
        OpenDashboard("Saved tasks");
        dashboard?.Review((JsonObject)data!);
    }

    private void SetPanel(Show what)
    {
        panel = what;
        if (what == Show.Chat) Fill(chat);
        Layout();
    }

    private void Fill(IEnumerable<UIElement> items)
    {
        Items.Children.Clear();
        foreach (var item in items) Items.Children.Add(item);
        DispatcherQueue.TryEnqueue(DispatcherQueuePriority.Low, () => { Scroll.UpdateLayout(); Scroll.ChangeView(null, panel == Show.Search ? 0 : Scroll.ScrollableHeight, null, true); });
    }

    private void Say(UIElement item)
    {
        chat.Add(item);
        if (chat.Count > 60) chat.RemoveAt(0);
        if (panel == Show.Chat) SetPanel(Show.Chat);
    }

    private static Border Bubble(UIElement content, bool mine = false) => new()
    {
        Child = content, Padding = new(12, 8, 12, 9), CornerRadius = new(12), MaxWidth = 420, Background = Ui.Brush(mine ? 0xFF1D3A7Au : 0x1FFFFFFFu),
        HorizontalAlignment = mine ? HorizontalAlignment.Right : HorizontalAlignment.Left,
    };

    private void OnEvent(string type, JsonObject e)
    {
        switch (type)
        {
            case "started" or "reply":
                Say(Bubble(Ui.Text(e.Str("text")), true));
                ended = "";
                if (open && type == "started") SetPanel(Show.Chat);
                break;
            case "finished":
                Finished(e);
                break;
            case "notice":
                Say(Bubble(Ui.Text(e.Str("text"), opacity: 0.85)));
                break;
            case "auto_approved":
                Say(Ui.Text($"Allowed by your rules: {e.Str("text")}", 11, opacity: 0.7));
                break;
            case "cue":
                overlay.Cue(e);
                break;
            case "recording":
                bool was = recording != "";
                if (e.Bool("on")) recording = $"Recording · {e.Int("count")} step{(e.Int("count") == 1 ? "" : "s")}" + (e.Str("last") is { Length: > 0 } last ? $" · {last}" : "");
                else if (was && recording.StartsWith("Recording")) EndLesson();  // it was too long and stopped by itself
                break;
            case "blanks":
                AskBlanks(e);
                break;
            case "state":
                _ = LoadSettings();
                OfferToContinue();
                break;
        }
    }

    /// <summary>After a crash or a restart in the middle of a task, once.</summary>
    private async void OfferToContinue()
    {
        if (offered) return;
        offered = true;
        var (data, _) = await server.Get("unfinished");
        var task = data.List("").FirstOrDefault(t => t.Str("outcome") == "interrupted");
        if (task == null || server.Tasks.Count > 0) return;
        var parts = task["plan"].List("parts");
        Border card = null!;
        void Close() { chat.Remove(card); SetPanel(Show.Nothing); }
        card = Bubble(Ui.Column(8, Ui.Text($"I was stopped in the middle of \"{task["plan"].Str("title")}\", with {parts.Count(p => p.Bool("done"))} of {parts.Count} done. Shall I continue?"),
            Ui.Row(8, Small("Continue", () => { Close(); server.Do("resume", ("task", task.Int("id"))); }), Small("Not now", () => { Close(); _ = server.Call(HttpMethod.Post, $"tasks/{task.Int("id")}/later"); }))));
        Say(card);
        SetPanel(Show.Chat);
    }

    private void Finished(JsonObject e)
    {
        int task = e.Int("task");
        string outcome = e.Str("outcome"), file = e.Str("file");
        var actions = Ui.Row(8);
        if (outcome == "done") actions.Children.Add(Small("Save as task", () => SaveAs(task, actions)));
        if (outcome is "partial" or "error" or "stopped" && file != "") actions.Children.Add(Small("Continue", () => server.Do("resume", ("task", task))));
        if (file != "") actions.Children.Add(Small("Checklist", () => OpenFile(file)));
        if (e.Bool("can_undo")) actions.Children.Add(Small("Undo", async () =>
        {
            var (data, error) = await server.Call(HttpMethod.Post, $"tasks/{task}/undo");
            Say(Bubble(Ui.Text(error != "" ? error : data.Str("message"))));
        }));
        Say(Bubble(Ui.Column(8, Ui.Text(e.Str("text")), actions.Children.Count > 0 ? actions : null)));
        ended = outcome is "done" or "chat" ? "finished" : outcome == "stopped" ? "" : "problem";
        calm.Interval = TimeSpan.FromSeconds(ended == "problem" ? 30 : 4);
        calm.Start();
        shownTask = changing = 0;
        SetPanel(Show.Chat);  // the answer is shown even if the bar was closed
        Refresh();
    }

    private static Button Small(string text, Action click)
    {
        var button = Ui.Button(text, click);
        button.Padding = new(10, 3, 10, 4);
        ((TextBlock)button.Content).FontSize = 11;
        return button;
    }

    internal static void OpenFile(string path)
    {
        if (File.Exists(path)) Process.Start(new ProcessStartInfo("notepad.exe") { ArgumentList = { path } });
        else if (Directory.Exists(path)) Process.Start(new ProcessStartInfo("explorer.exe") { ArgumentList = { path } });
    }

    private void SaveAs(int task, StackPanel actions)
    {
        var name = new TextBox { PlaceholderText = "Name, such as Monday report", FontFamily = Ui.Sora, Width = 230, FontSize = 12 };
        async void Save()
        {
            if (name.Text.Trim() == "") return;
            var (_, error) = await server.Call(HttpMethod.Post, $"tasks/{task}/save", new JsonObject { ["name"] = name.Text.Trim() });
            Say(Ui.Text(error != "" ? error : $"Saved. Type \"{name.Text.Trim()}\" to run it again.", 12, opacity: 0.8));
        }
        name.KeyDown += (_, k) => { if (k.Key == VirtualKey.Enter) Save(); };
        actions.Children.Clear();
        actions.Children.Add(name);
        actions.Children.Add(Small("Save", Save));
        SetOpen(true);
        name.Focus(FocusState.Programmatic);
    }

    private void AskBlanks(JsonObject e)
    {
        var boxes = e.Texts("blanks").Select(b => (Name: b, Box: new TextBox { Header = b, FontFamily = Ui.Sora, FontSize = 12 })).ToList();
        var card = Ui.Column(8, Ui.Text(e.Str("name"), 14, true));
        foreach (var (_, box) in boxes) card.Children.Add(box);
        card.Children.Add(Ui.Button("Start", () =>
        {
            var answers = new JsonObject();
            foreach (var (name, box) in boxes) if (box.Text.Trim() != "") answers[name] = box.Text.Trim();
            server.Do("run_saved", ("id", e.Int("saved")), ("answers", answers));
        }, true));
        Say(Bubble(card));
        SetPanel(Show.Chat);
    }

    // Questions
    private void ShowPending(JsonObject? pending)
    {
        string id = pending.Str("id");
        if (id == pendingId) return;
        pendingId = id;
        chat.RemoveAll(c => c is Border { Tag: "pending" });
        if (pending == null)
        {
            if (panel == Show.Chat) SetPanel(server.Main?.Bool("screen") == true ? Show.Nothing : Show.Chat);
            return;
        }
        var card = Ui.Column(10);
        var buttons = Ui.Row(8);
        void Answer(string text) => server.Do("answer", ("id", id), ("text", text));
        switch (pending.Str("type"))
        {
            case "plan":
                card.Children.Add(Ui.Text(pending.Str("title"), 14, true));
                card.Children.Add(Ui.Text(pending.Str("text"), opacity: 0.85));
                foreach (var part in pending.List("parts"))
                    card.Children.Add(Ui.Line(1, 8, Ui.Mark(""), Ui.Column(1, Ui.Text(part.Str("title")), Ui.Text((pending.Bool("watch") ? "" : "Done when: ") + part.Str("done_when"), 11, opacity: 0.65))));
                buttons.Children.Add(Ui.Button("Start", () => server.Do("agree", ("id", id)), true));
                buttons.Children.Add(Ui.Button("Cancel", () => server.Do("stop", ("task", pending.Int("task")))));
                card.Children.Add(Ui.Text("Or type what to change.", 11, opacity: 0.65));
                break;
            case "question":
                card.Children.Add(Ui.Text(pending.Str("text"), 14, true));
                foreach (var option in pending.Texts("options")) buttons.Children.Add(Ui.Button(option, () => Answer(option)));
                if (buttons.Children.Count == 0) card.Children.Add(Ui.Text("Type your answer in the bar.", 11, opacity: 0.65));
                break;
            default:
                bool serious = pending.Bool("serious");
                card.Children.Add(Ui.Row(8, Ui.Mark("needs"), Ui.Text(serious ? "Please check this" : "Allow this?", 14, true)));
                card.Children.Add(Ui.Text(pending.Str("reason")));
                if (pending.Str("app") != "") card.Children.Add(Ui.Text("In: " + pending.Str("app"), 11, opacity: 0.65));
                if (pending.Str("text") != "") card.Children.Add(new Border { Child = Ui.Text(pending.Str("text"), 12), Padding = new(10, 7, 10, 7), CornerRadius = new(8), Background = Ui.Brush(0x33000000) });
                void Allow(string extra) => server.Do("approve", ("id", id), ("ok", true), (extra, true));
                buttons.Children.Add(Ui.Button("Allow once", () => Allow("once"), true));
                buttons.Children.Add(Ui.Button("Don't", () => server.Do("approve", ("id", id), ("ok", false))));
                if (pending.Bool("can_always"))
                {
                    buttons.Children.Add(Ui.Button("Always", () => Allow("always")));
                    buttons.Children.Add(Ui.Button("This task", () => Allow("trust")));
                }
                break;
        }
        card.Children.Add(buttons);
        var bubble = Bubble(card);
        bubble.Tag = "pending";
        bubble.BorderBrush = new SolidColorBrush(Ui.StateColor("needs"));
        bubble.BorderThickness = new(1);
        chat.Add(bubble);
        SetPanel(Show.Chat);
    }

    // Opening and closing
    private void SetOpen(bool on)
    {
        if (on == open) return;
        open = on;
        SetExStyle(Native.NoActivate, !on);  // only the open bar may take the keyboard
        if (!on)
        {
            changing = 0;
            if (panel == Show.Search || pendingId == "") SetPanel(Show.Nothing);
        }
        Refresh();
        if (!on) return;
        Native.SetForegroundWindow(hwnd);
        Ask.Focus(FocusState.Programmatic);
        Ask.PlaceholderText = server.Connected ? "Ask Lucky AI anything…" : "Starting…";
    }

    private void OnPressed(object sender, PointerRoutedEventArgs e)
    {
        var point = e.GetCurrentPoint(Root);
        if (!point.Properties.IsLeftButtonPressed) return;
        pressed = Cat.CapturePointer(e.Pointer);
        dragged = false;
        origin = new() { X = AppWindow.Position.X, Y = AppWindow.Position.Y };
        // Where the button went down, not where the mouse is by now, so the cat stays under the finger.
        double scale = Scale * size;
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
        if (!click) return;
        if (!open && chat.Count > 0 && server.Main == null && ended != "") SetPanel(Show.Chat);
        SetOpen(!open);
    }

    private void OnCaptureLost(object sender, PointerRoutedEventArgs e) => pressed = false;
    private void OnDouble(object sender, DoubleTappedRoutedEventArgs e) => OpenDashboard("Tasks");
    private void OnHistory(object sender, RoutedEventArgs e) => OpenDashboard("Tasks");
    private void OnSettings(object sender, RoutedEventArgs e) => OpenDashboard("Settings");

    internal void OpenDashboard(string page)
    {
        SetOpen(false);
        if (dashboard == null)
        {
            dashboard = new DashboardWindow(server, () => _ = LoadSettings());
            dashboard.Closed += (_, _) => dashboard = null;
        }
        dashboard.Go(page);
        dashboard.Restore();
    }

    private void OnMenu(object sender, RightTappedRoutedEventArgs e)
    {
        var menu = new MenuFlyout();
        void Add(string text, string glyph, Action click)
        {
            var item = new MenuFlyoutItem { Text = text, Icon = Ui.Icon(glyph), FontFamily = Ui.Sora };
            item.Click += (_, _) => click();
            menu.Items.Add(item);
        }
        Add("Tasks", "\uE8FD", () => OpenDashboard("Tasks"));
        Add("Settings", "\uE713", () => OpenDashboard("Settings"));
        Add("Teach by showing", "\uE7C8", Teach);
        Add("New conversation", "\uE70F", NewConversation);
        var all = new ToggleMenuFlyoutItem { Text = "Approve all in this conversation", IsChecked = server.ApproveAll, FontFamily = Ui.Sora };
        all.Click += (_, _) => server.Do("approve_all", ("on", all.IsChecked));
        menu.Items.Add(all);
        menu.Items.Add(new MenuFlyoutSeparator());
        Add("Quit Lucky AI", "\uE711", async () => { await server.Quit(); Application.Current.Exit(); });
        menu.ShowAt(Cat, e.GetPosition(Cat));
    }

    private void Teach()
    {
        OpenDashboard("Saved tasks");
        dashboard?.Teach();
    }

    private void NewConversation()
    {
        server.Do("new");
        chat.Clear();
        if (panel == Show.Chat) SetPanel(Show.Nothing);
    }

    private void OnChange(object sender, RoutedEventArgs e)
    {
        changing = server.Main.Int("id");
        SetOpen(true);
        Refresh();
        Ask.PlaceholderText = "What should change?";
        Ask.Focus(FocusState.Programmatic);
    }

    private void OnPause(object sender, RoutedEventArgs e) =>
        server.Do("pause", ("on", server.Main.Str("state") != "paused"), ("task", server.Main.Int("id")));

    private void OnStop(object sender, RoutedEventArgs e)
    {
        if (server.Main != null) server.Do("stop", ("task", server.Main.Int("id")));
        else if (recording.StartsWith("Recording")) EndLesson();
    }

    // Typing and searching
    private void OnAskKey(object sender, KeyRoutedEventArgs e)
    {
        switch (e.Key)
        {
            case VirtualKey.Enter:
                e.Handled = true;
                if (panel == Show.Search && chosen >= 0) Choose(chosen);
                else Send();
                break;
            case VirtualKey.Tab when panel == Show.Search:
                e.Handled = true;
                Send();
                break;
            case VirtualKey.Down or VirtualKey.Up when panel == Show.Search:
                e.Handled = true;
                chosen = Math.Clamp(chosen + (e.Key == VirtualKey.Down ? 1 : -1), -1, found.Count - 1);
                DrawFound();
                break;
            case VirtualKey.Escape:
                e.Handled = true;
                SetOpen(false);
                break;
        }
    }

    private int search;

    private async void OnAskText(object sender, TextChangedEventArgs e)
    {
        int mine = ++search;
        string text = Ask.Text.Trim();
        if (text.Length < 2 || changing != 0 || pendingId != "")
        {
            if (panel == Show.Search) SetPanel(Show.Nothing);
            return;
        }
        await Task.Delay(120);
        if (mine != search) return;
        var (saved, _) = await server.Get("lists/saved");
        var (unfinished, _) = await server.Get("unfinished");
        if (mine != search) return;
        found.Clear();
        bool Has(string name) => name.Contains(text, StringComparison.CurrentCultureIgnoreCase);
        foreach (var s in saved.List("").Where(s => Has(s.Str("name"))).Take(5))
            found.Add((s.Str("name"), "Saved task", "\uE734", () => server.Do("run_saved", ("id", s.Int("id")))));
        foreach (var t in unfinished.List("").Where(t => Has(t.Str("command")) || "continue".StartsWith(text, StringComparison.OrdinalIgnoreCase)).Take(4))
            found.Add((t["plan"].Str("title"), $"Unfinished, {t["plan"].List("parts").Count(p => p.Bool("done"))} of {t["plan"].List("parts").Count} done", "\uE8A5", () => server.Do("resume", ("task", t.Int("id")))));
        (string, string, Action)[] commands =
        [
            ("Tasks", "\uE8FD", () => OpenDashboard("Tasks")), ("Saved tasks", "\uE734", () => OpenDashboard("Saved tasks")),
            ("Schedules", "\uE823", () => OpenDashboard("Schedules")), ("Memory", "\uE77B", () => OpenDashboard("Memory")),
            ("Permissions", "\uEA18", () => OpenDashboard("Permissions")), ("Daily report", "\uE9D9", () => OpenDashboard("Reports")),
            ("Settings", "\uE713", () => OpenDashboard("Settings")), ("New conversation", "\uE70F", NewConversation),
            ("Watch my computer for 30 minutes", "\uE7B3", () => server.Do("run", ("text", "Watch my computer for 30 minutes, then report."))),
            ("Teach by showing", "\uE7C8", Teach),
            ("Open checklist folder", "\uE838", async () => OpenFile((await server.Get("config")).Data.Str("tasks_folder"))),
        ];
        foreach (var (name, glyph, run) in commands.Where(c => Has(c.Item1)).Take(5)) found.Add((name, "Command", glyph, run));
        // Enter only runs a result when the words are the start of its name. A normal sentence goes to the AI.
        chosen = found.FindIndex(f => f.Name.StartsWith(text, StringComparison.CurrentCultureIgnoreCase));
        if (found.Count > 0) { SetPanel(Show.Search); DrawFound(); }
        else if (panel == Show.Search) SetPanel(Show.Nothing);
    }

    private void DrawFound()
    {
        var rows = new List<UIElement>();
        for (int i = 0; i < found.Count; i++)
        {
            int index = i;
            var (name, info, glyph, _) = found[i];
            var row = new Button
            {
                Content = Ui.Line(1, 12, Ui.Icon(glyph), Ui.Text(name, 13, lines: 1), Ui.Text(info, 11, opacity: 0.65, lines: 1)), HorizontalAlignment = HorizontalAlignment.Stretch,
                HorizontalContentAlignment = HorizontalAlignment.Stretch, BorderThickness = new(0), CornerRadius = new(8), Background = Ui.Brush(i == chosen ? 0x33FFFFFFu : 0), Padding = new(10, 8, 10, 8),
            };
            row.Click += (_, _) => Choose(index);
            rows.Add(row);
        }
        rows.Add(Ui.Text(chosen >= 0 ? "Enter  run     Tab  ask Lucky AI     Up and Down  choose" : "Enter  ask Lucky AI     Up and Down  choose", 11, opacity: 0.6));
        Fill(rows);
    }

    private void Choose(int index)
    {
        var run = found[index].Run;
        Clear();
        SetPanel(Show.Nothing);
        run();
    }

    private void Clear() { search++; Ask.Text = ""; }

    private void OnSend(object sender, RoutedEventArgs e) => Send();

    private void Send()
    {
        string text = Ask.Text.Trim();
        if (text == "") return;
        if (!server.Connected) { Ask.PlaceholderText = "Not connected yet. Try again in a moment."; return; }
        Clear();
        server.Do("run", ("text", text), ("task", changing != 0 ? changing : pendingId != "" ? server.Main.Int("id") : 0));
        changing = 0;
        SetPanel(Show.Chat);
        Refresh();
    }
}
