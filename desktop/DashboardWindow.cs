using System.Text.Json.Nodes;
using Microsoft.UI;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;

namespace LuckyAI;

/// <summary>Tasks, saved tasks, memory, permissions, reports and settings. Follows Windows light or dark mode.</summary>
public sealed partial class DashboardWindow : Window
{
    private static readonly (string Name, string Glyph)[] Pages =
    [
        ("Tasks", "\uE8FD"), ("Saved tasks", "\uE734"), ("Schedules", "\uE823"), ("Memory", "\uE77B"), ("Permissions", "\uEA18"), ("Reports", "\uE9D9"), ("Settings", "\uE713"),
    ];

    private readonly Server server;
    private readonly Action settingsChanged;
    private Action? tick;  // moves the time of the running task on
    private int typedFor, opened;
    private string typed = "";
    private bool typing;  // a new drawing must not take the text box away from the user
    private readonly Grid root = new();
    private readonly StackPanel menu = Ui.Column(4), list = Ui.Column(0), detail = Ui.Column(12);
    private readonly TextBlock heading = Ui.Text("Tasks", 18, true, 1, 1), cost = Ui.Text("", 11, opacity: 0.7);
    private readonly Border side, left, right;
    private readonly ScrollViewer rightScroll;
    private readonly ColumnDefinition detailColumn = new() { Width = new(1, GridUnitType.Star) };
    private string page = "";
    private int selected;
    private bool drawing, again;

    internal DashboardWindow(Server server, Action settingsChanged)
    {
        (this.server, this.settingsChanged) = (server, settingsChanged);
        Title = "Lucky AI";
        if (Environment.GetEnvironmentVariable("LUCKY_AI_DARK") == "1") root.RequestedTheme = ElementTheme.Dark;  // for the checks
        double scale = Native.GetDpiForWindow(WinRT.Interop.WindowNative.GetWindowHandle(this)) / 96.0;
        var area = DisplayArea.Primary.WorkArea;
        int width = Math.Min((int)(1040 * scale), area.Width - 40), height = Math.Min((int)(640 * scale), area.Height - 40);
        AppWindow.MoveAndResize(new(area.X + (area.Width - width) / 2, area.Y + (area.Height - height) / 2, width, height));
        AppWindow.SetIcon(Path.Combine(AppContext.BaseDirectory, "Assets", "lucky.ico"));

        root.ColumnDefinitions.Add(new() { Width = new(208) });
        root.ColumnDefinitions.Add(new() { Width = new(1, GridUnitType.Star) });
        root.ColumnDefinitions.Add(detailColumn);
        var logo = new Image { Source = new Microsoft.UI.Xaml.Media.Imaging.BitmapImage(new("ms-appx:///Assets/cat/ready.png")), Width = 34 };
        var top = Ui.Column(12, Ui.Row(10, logo, Ui.Text("Lucky AI", 15, true, 1, 1)), menu);
        side = new Border { Padding = new(12, 16, 12, 14), Child = new Grid { Children = { top, cost } } };
        cost.VerticalAlignment = VerticalAlignment.Bottom;
        cost.Margin = new(8, 0, 0, 0);
        left = new Border { BorderThickness = new(1, 0, 0, 0), Child = Page(heading, list) };
        rightScroll = new ScrollViewer { Content = detail, Padding = new(20, 18, 20, 18) };
        right = new Border { BorderThickness = new(1, 0, 0, 0), Child = rightScroll };
        Grid.SetColumn(left, 1);
        Grid.SetColumn(right, 2);
        root.Children.Add(side);
        root.Children.Add(left);
        root.Children.Add(right);
        Content = root;
        root.ActualThemeChanged += (_, _) => Paint();
        root.Loaded += (_, _) => Paint();
        server.Changed += Update;
        var second = DispatcherQueue.CreateTimer();
        second.Interval = TimeSpan.FromSeconds(1);
        second.Tick += (_, _) => { if (page == "Tasks") tick?.Invoke(); };
        second.Start();
        Closed += (_, _) => second.Stop();
        server.Event += OnEvent;
        Closed += (_, _) => { server.Changed -= Update; server.Event -= OnEvent; };
    }

    private static Grid Page(TextBlock heading, StackPanel list)
    {
        heading.Margin = new(18, 16, 18, 12);
        var grid = new Grid();
        grid.RowDefinitions.Add(new() { Height = GridLength.Auto });
        grid.RowDefinitions.Add(new() { Height = new(1, GridUnitType.Star) });
        var scroll = new ScrollViewer { Content = list, Padding = new(10, 0, 10, 16) };
        Grid.SetRow(scroll, 1);
        grid.Children.Add(heading);
        grid.Children.Add(scroll);
        return grid;
    }

    private bool Dark => root.ActualTheme == ElementTheme.Dark;
    private SolidColorBrush Card => Ui.Brush(Dark ? 0x12FFFFFFu : 0xFFFFFFFFu);
    private SolidColorBrush Thin => Ui.Brush(Dark ? 0x22FFFFFFu : 0x1F0A1430u);

    /// <summary>Calm charcoal and navy, or their light versions.</summary>
    private void Paint()
    {
        root.Background = Ui.Brush(Dark ? 0xFF12151Du : 0xFFF5F7FBu);
        side.Background = Ui.Brush(Dark ? 0xFF0C1020u : 0xFFE9EEF8u);
        left.BorderBrush = right.BorderBrush = Thin;
        var bar = AppWindow.TitleBar;
        bar.BackgroundColor = bar.InactiveBackgroundColor = bar.ButtonBackgroundColor = bar.ButtonInactiveBackgroundColor = ((SolidColorBrush)side.Background).Color;
        bar.ForegroundColor = bar.ButtonForegroundColor = Dark ? Colors.White : Colors.Black;
        DrawMenu();
        Draw();
    }

    internal void Go(string name)
    {
        page = name;
        selected = 0;
        detail.Children.Clear();
        DrawMenu();
        Draw();
    }

    /// <summary>Lucky AI needs the screen now.</summary>
    internal void StepAside() => (AppWindow.Presenter as OverlappedPresenter)?.Minimize();

    internal void Restore()
    {
        if (AppWindow.Presenter is not OverlappedPresenter p) return;
        if (p.State == OverlappedPresenterState.Minimized) p.Restore();
        p.IsAlwaysOnTop = true;  // Windows may refuse the front place, so the window is lifted above the others once
        Activate();
        p.IsAlwaysOnTop = false;
    }

    private Task Ready()
    {
        var ready = new TaskCompletionSource();
        if (root.IsLoaded) ready.SetResult();
        else root.Loaded += (_, _) => ready.TrySetResult();
        return ready.Task;
    }

    /// <summary>Teach by showing: explains what is recorded, and starts only on the user's click.</summary>
    internal async void Teach()
    {
        await Ready();
        if (!await Message("Teach by showing", "Do the job once, the way you always do it. Lucky AI writes down what you click, the shortcuts you press and the text you put in fields.\n\n"
            + "It never records passwords, private apps or private browser windows. When you are done, press the square in Lucky AI's bar. The steps are then sent to your AI provider to be tidied, and you review them before anything is saved.", "Record")) return;
        var (_, error) = await server.Call(HttpMethod.Post, "record/start");
        if (error != "") await Message("Not recording", error); else StepAside();
    }

    internal async void Review(JsonObject draft)
    {
        await Ready();
        TextBox Box(string header, string text, bool tall = false) => new() { AcceptsReturn = tall /* before Text, or only the first line stays */, Header = Ui.Text(header, 12), Text = text, FontFamily = Ui.Sora, FontSize = 12, TextWrapping = TextWrapping.Wrap, MinWidth = 440, MaxHeight = tall ? 230 : 90 };
        var name = Box("Name", draft.Str("name"));
        var command = Box("What it does", draft.Str("command"));
        var steps = Box("Steps, one on each line. Change or delete what is wrong.", string.Join("\r", draft.Texts("steps")), true);
        var dialog = new ContentDialog
        {
            XamlRoot = root.XamlRoot, Title = "Is this what you showed me?", FontFamily = Ui.Sora, RequestedTheme = root.ActualTheme, DefaultButton = ContentDialogButton.Primary,
            Content = new ScrollViewer { Content = Ui.Column(10, name, command, steps, Ui.Text("Words in square brackets, such as [person], are asked each time you run it.", 11, opacity: 0.7)) },
            PrimaryButtonText = "Save", CloseButtonText = "Throw away",
        };
        while (await dialog.ShowAsync() == ContentDialogResult.Primary)
        {
            var lines = steps.Text.Split('\r', '\n').Where(l => l.Trim() != "").Select(l => (JsonNode)l.Trim()).ToArray();
            var (_, error) = await server.Call(HttpMethod.Post, "record/save", new JsonObject { ["name"] = name.Text.Trim(), ["command"] = command.Text.Trim(), ["steps"] = new JsonArray(lines), ["parts"] = draft["parts"]?.DeepClone() ?? new JsonArray() });
            if (error == "") break;
            await Message("Not saved", error);
        }
        Draw();
    }

    private void OnEvent(string type, JsonObject e)
    {
        if (type == "finished" && page is "Tasks" or "Reports") Draw();
        if (type == "telegram" && page == "Settings") Draw();
    }

    private void Update()
    {
        cost.Text = server.Connected ? $"Today {Ui.Money(server.Today)}" : "Not connected";
        if (page == "Tasks") Draw();
    }

    private void DrawMenu()
    {
        menu.Children.Clear();
        var start = Ui.Button("New task", () => { AppWindow.Hide(); Close(); }, true, "\uE70F");
        start.HorizontalAlignment = HorizontalAlignment.Stretch;
        start.HorizontalContentAlignment = HorizontalAlignment.Left;
        start.Margin = new(0, 0, 0, 8);
        ToolTipService.SetToolTip(start, "Closes this window. Click the cat and type your task.");
        menu.Children.Add(start);
        foreach (var (name, glyph) in Pages)
        {
            var item = Ui.Button(name, () => Go(name), glyph: glyph);
            item.HorizontalAlignment = HorizontalAlignment.Stretch;
            item.HorizontalContentAlignment = HorizontalAlignment.Left;
            item.BorderThickness = new(0);
            item.Background = name == page ? (Dark ? Ui.Brush(0x22FFFFFF) : Ui.Brush(0xFFFFFFFF)) : Ui.Brush(0);
            menu.Children.Add(item);
        }
    }

    private async void Draw()
    {
        if (drawing) { again = true; return; }  // one drawing at a time, then once more with the newest data
        drawing = true;
        do
        {
            again = false;
            heading.Text = page;
            bool split = page == "Tasks";
            right.Visibility = split ? Visibility.Visible : Visibility.Collapsed;
            detailColumn.Width = split ? new(1, GridUnitType.Star) : new(0);
            var rows = page switch
            {
                "Tasks" => await TasksPage(), "Saved tasks" => await SavedPage(), "Schedules" => await SchedulesPage(),
                "Memory" => await MemoryPage(), "Permissions" => await PermissionsPage(), "Reports" => await ReportsPage(),
                "Settings" => await SettingsPage(), _ => [],
            };
            list.Children.Clear();
            list.Spacing = split ? 0 : 8;
            list.Margin = split ? new(0) : new(8, 0, 8, 0);  // in line with the heading
            foreach (var row in rows) list.Children.Add(row);
        } while (again);
        drawing = false;
    }

    // Tasks
    private async Task<List<UIElement>> TasksPage()
    {
        var (data, error) = await server.Get("history");
        if (error != "") return [Ui.Text(error)];
        var old = data.List("").Where(t => t.Str("outcome") != "chat" && !server.Tasks.ContainsKey(t.Int("id"))).ToList();
        var now = server.Tasks.Values.ToList();
        int newest = now.Count > 0 ? now.Max(t => t.Int("id")) : 0;
        if (newest > opened) opened = selected = newest;  // a task that just started is shown at once
        var rows = new List<UIElement>();
        void Group(string title, string state, List<JsonObject> items)
        {
            if (items.Count == 0) return;
            rows.Add(new Border { Padding = new(10, 10, 10, 6), Child = Ui.Row(10, Ui.Mark(state), Ui.Text($"{title}  {items.Count}", 13, true, 1, 1)) });
            foreach (var item in items) rows.Add(TaskRow(item, state));
        }
        Group("Needs you", "needs", now.Where(t => t.Str("state") == "needs").ToList());
        Group("Working", "working", now.Where(t => t.Str("state") is "working" or "thinking" or "paused").ToList());
        Group("Up next", "queued", now.Where(t => t.Str("state") == "queued").ToList());
        Group("Not finished", "problem", old.Where(t => t.Str("outcome") != "done").Take(30).ToList());
        Group("Done", "finished", old.Where(t => t.Str("outcome") == "done").Take(60).ToList());
        if (rows.Count == 0) rows.Add(Ui.Text("No tasks yet. Click the cat and type what you need.", opacity: 0.7));
        var all = now.Concat(old).ToList();
        if (all.Count > 0 && all.All(t => t.Int("id") != selected)) selected = all[0].Int("id");
        ShowTask(all.FirstOrDefault(t => t.Int("id") == selected));
        return rows;
    }

    private static JsonNode? PlanOf(JsonObject task) => task["plan"] is JsonObject plan ? plan : task;
    private static string TitleOf(JsonObject task) => PlanOf(task).Str("title") is { Length: > 0 } t ? t : task.Str("command") + task.Str("text");

    private Button TaskRow(JsonObject task, string state)
    {
        int id = task.Int("id");
        var parts = PlanOf(task).List("parts");
        string end = parts.Count > 1 ? $"{parts.Count(p => p.Bool("done"))} of {parts.Count}" : task.Str("time") is { Length: > 15 } time ? time[5..16].Replace('T', ' ') : "";
        var row = new Button
        {
            Content = Ui.Line(1, 10, Ui.Mark(state), Ui.Text(TitleOf(task), 13, lines: 1), Ui.Text(end, 11, opacity: 0.7, lines: 1)),
            HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Stretch, BorderThickness = new(0, 0, 0, 1), BorderBrush = Thin,
            CornerRadius = new(6), Padding = new(12, 9, 12, 10), Background = id == selected ? Ui.Brush(Dark ? 0xFF1B2A4Au : 0xFFDCE7FBu) : Ui.Brush(0),
        };
        AutomationProperties.SetName(row, TitleOf(task));
        row.Click += (_, _) => { selected = id; Draw(); };
        return row;
    }

    private void ShowTask(JsonObject? task)
    {
        detail.Children.Clear();
        if (task == null) return;
        int id = task.Int("id");
        var plan = PlanOf(task);
        var parts = plan.List("parts");
        bool live = server.Tasks.ContainsKey(id);
        string state = task.Str("state");
        detail.Children.Add(Ui.Text(TitleOf(task), 16, true));
        string Facts() => string.Join(" · ", new[]
        {
            live ? Ui.StateWord(state) : task.Str("time").Replace('T', ' '), live ? task.Str("app") : plan.Str("app"),
            Ui.Time(live ? Math.Floor(Server.Elapsed(task)) : task.Num("seconds")), Ui.Money(task.Num("cost"), task.Num("unpriced") > 0 || task.Bool("unpriced")),
        }.Where(t => t != ""));
        var facts = Ui.Text(Facts(), 11, opacity: 0.7);
        detail.Children.Add(facts);
        tick = live ? () => facts.Text = Facts() : null;
        string words = task.Str("command") + task.Str("text");
        if (words != TitleOf(task)) detail.Children.Add(Ui.Text(words, 12, opacity: 0.85));
        if (live && (task.Str("now") + task.Str("note")) != "") detail.Children.Add(Ui.Text("Now: " + (task.Str("now") is { Length: > 0 } doing ? doing : task.Str("note")), 13, true));
        if (live && state == "queued") detail.Children.Add(Ui.Text("Why this place: " + task.Str("why"), 11, opacity: 0.7));
        for (int i = 0; i < parts.Count; i++)
        {
            var part = parts[i];
            bool done = part.Bool("done"), now = live && !done && (i == 0 || parts[i - 1].Bool("done"));
            string below = done ? part.Str("proof") : "Done when: " + part.Str("done_when");
            detail.Children.Add(Ui.Line(1, 10, Ui.Mark(done ? "finished" : now ? "working" : ""), Ui.Column(1, Ui.Text(part.Str("title"), 13), Ui.Text(below, 11, opacity: 0.65))));
        }
        if (task.Str("answer") != "") detail.Children.Add(new Border { Child = Ui.Text(task.Str("answer"), 12), Padding = new(12, 9, 12, 10), CornerRadius = new(8), Background = Card });
        var buttons = new List<Button>();
        if (live)
        {
            buttons.Add(Ui.Button(state == "paused" ? "Continue" : "Pause", () => server.Do("pause", ("on", state != "paused"), ("task", id))));
            buttons.Add(Ui.Button("Stop", () => server.Do("stop", ("task", id))));
            if (state == "queued")
            {
                var waiting = server.Tasks.Values.Where(t => t.Str("state") == "queued").Select(t => t.Int("id")).ToList();
                if (waiting.Count > 1 && waiting[0] != id) buttons.Add(Ui.Button("Do this first", () =>
                {
                    waiting.Remove(id);
                    waiting.Insert(0, id);
                    server.Do("order", ("ids", new JsonArray([.. waiting.Select(w => (JsonNode)w)])));
                }));
            }
        }
        else
        {
            if (task.Str("outcome") != "done" && parts.Any(p => !p.Bool("done"))) buttons.Add(Ui.Button("Continue", () => server.Do("resume", ("task", id)), true));
            if (task.Bool("can_undo")) buttons.Add(Ui.Button("Undo", async () => await Say(await server.Call(HttpMethod.Post, $"tasks/{id}/undo"))));
            if (task.Str("outcome") == "done" && parts.Count > 0) buttons.Add(Ui.Button("Save as task", () => SaveTask(id, TitleOf(task))));
            buttons.Add(Ui.Button("Delete", async () => { await server.Call(HttpMethod.Delete, $"tasks/{id}"); Draw(); }));
        }
        if (plan.Str("file") is { Length: > 0 } file && File.Exists(file)) buttons.Add(Ui.Button("Checklist", () => FloatWindow.OpenFile(file)));
        for (int i = 0; i < buttons.Count; i += 3) detail.Children.Add(Ui.Row(8, [.. buttons.Skip(i).Take(3)]));
        if (live)
        {
            var change = new TextBox { PlaceholderText = "Change something…", FontFamily = Ui.Sora, FontSize = 13, Text = typedFor == id ? typed : "" };
            change.SelectionStart = change.Text.Length;
            change.TextChanged += (_, _) => (typedFor, typed) = (id, change.Text);
            if (typing && typedFor == id) change.Loaded += (_, _) => change.Focus(FocusState.Programmatic);
            change.GotFocus += (_, _) => (typedFor, typing) = (id, true);
            change.LostFocus += (_, _) => { if (change.IsLoaded) typing = false; };
            change.KeyDown += (_, k) =>
            {
                if (k.Key != Windows.System.VirtualKey.Enter || change.Text.Trim() == "") return;
                server.Do("run", ("text", change.Text.Trim()), ("task", id));
                change.Text = "";
            };
            detail.Children.Add(change);
        }
        var steps = task.Texts("steps");
        if (live)
        {
            foreach (var step in steps.TakeLast(10).Reverse())  // newest on top
            {
                string mark = step.StartsWith("[ok]") || step.StartsWith("[ticked]") ? "finished" : step.StartsWith("[failed]") || step.StartsWith("[not ticked]") ? "problem" : step.StartsWith("[not finished]") ? "working" : "queued";
                int end = step.IndexOf(": ");
                detail.Children.Add(Ui.Line(1, 10, Ui.Mark(mark), Ui.Text(end > 0 && step.StartsWith('[') ? step[(end + 2)..] : step, 12, lines: 2)));
            }
        }
        else if (steps.Count > 0)
            detail.Children.Add(new Expander { Header = Ui.Text(steps.Count == 1 ? "1 step" : $"All {steps.Count} steps", 12), Content = Ui.Text(string.Join("\n", steps.TakeLast(150)), 11, opacity: 0.8), HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Left });
    }

    private async Task Say((JsonNode? Data, string Error) answer)
    {
        Draw();
        await Message(answer.Error != "" ? "That did not work" : "Done", answer.Error != "" ? answer.Error : answer.Data.Str("message"));
    }

    private async Task<bool> Message(string title, string text, string yes = "")
    {
        var dialog = new ContentDialog
        {
            XamlRoot = root.XamlRoot, Title = title, Content = Ui.Text(text), CloseButtonText = yes == "" ? "Close" : "Cancel", PrimaryButtonText = yes, DefaultButton = yes == "" ? ContentDialogButton.Close : ContentDialogButton.Primary,
            FontFamily = Ui.Sora, RequestedTheme = root.ActualTheme,
        };
        return await dialog.ShowAsync() == ContentDialogResult.Primary;
    }

    private async Task<string> Prompt(string title, string text, string hint, bool long_ = false)
    {
        var box = new TextBox { AcceptsReturn = long_ /* before Text, or only the first line stays */, Text = text, PlaceholderText = hint, FontFamily = Ui.Sora, TextWrapping = TextWrapping.Wrap, MinWidth = 380, MaxHeight = 260 };
        var dialog = new ContentDialog { XamlRoot = root.XamlRoot, Title = title, Content = box, CloseButtonText = "Cancel", PrimaryButtonText = "Save", DefaultButton = ContentDialogButton.Primary, FontFamily = Ui.Sora, RequestedTheme = root.ActualTheme };
        return await dialog.ShowAsync() == ContentDialogResult.Primary ? box.Text.Trim() : "";
    }

    private async void SaveTask(int id, string title)
    {
        string name = await Prompt("Save as task", title, "Name, such as Monday report");
        if (name == "") return;
        var (_, error) = await server.Call(HttpMethod.Post, $"tasks/{id}/save", new JsonObject { ["name"] = name });
        if (error != "") await Message("Not saved", error); else Go("Saved tasks");
    }

    // The other pages
    private Border Item(string glyph, string title, string text, params UIElement[] buttons)
    {
        var row = Ui.Row(6, buttons);
        row.VerticalAlignment = VerticalAlignment.Center;
        return new Border
        {
            Padding = new(16, 12, 12, 13), CornerRadius = new(8), Background = Card, BorderBrush = Thin, BorderThickness = new(1),
            Child = Ui.Line(1, 14, Ui.Icon(glyph, 17), Ui.Column(2, Ui.Text(title, 13), text != "" ? Ui.Text(text, 11, opacity: 0.7) : null), row),
        };
    }

    private Button Trash(string path) => Ui.IconButton("\uE74D", "Delete", async () => { await server.Call(HttpMethod.Delete, path); Draw(); });

    private async Task<List<UIElement>> SavedPage()
    {
        var (data, error) = await server.Get("lists/saved");
        var rows = new List<UIElement> { Ui.Text("Type the name in the bar to run it. Put changing words in square brackets, such as: send [file] to [person].", 12, opacity: 0.7) };
        var teach = Ui.Button("Teach by showing", Teach, true, "\uE7C8");
        rows.Add(teach);
        foreach (var s in data.List(""))
        {
            int id = s.Int("id");
            rows.Add(Item("\uE734", s.Str("name"), s.Str("command") + $"\nUsed {s.Int("used")} times",
                Ui.Button("Run", () => server.Do("run_saved", ("id", id)), true),
                Ui.IconButton("\uE70F", "Change", async () =>
                {
                    string text = await Prompt("Change " + s.Str("name"), s.Str("command"), "What it should do", true);
                    if (text == "") return;
                    var (_, problem) = await server.Call(HttpMethod.Put, $"saved/{id}", new JsonObject { ["name"] = s.Str("name"), ["command"] = text });
                    if (problem != "") await Message("Not saved", problem);
                    Draw();
                }), Trash($"lists/saved/{id}")));
        }
        if (error != "" || rows.Count == 2) rows.Add(Ui.Text(error != "" ? error : "No saved tasks yet. After a task is done, choose \"Save as task\".", opacity: 0.7));
        return rows;
    }

    private async Task<List<UIElement>> SchedulesPage()
    {
        var (data, error) = await server.Get("schedules");
        var rows = new List<UIElement> { Ui.Text("Tasks that run automatically, even while you are away. Ask Lucky AI things like \"Every day at 09:00 organize my Downloads\" to add one.", 12, opacity: 0.7) };
        foreach (var s in data.List(""))
        {
            int id = s.Int("id");
            bool enabled = s.Bool("enabled");
            string when = s.Str("kind") switch { "daily" => $"Daily at {s.Str("spec")}", "interval" => $"Every {s.Str("spec")} min", _ => s.Str("spec").Replace('T', ' ') };
            string next = s.Str("next_run") is { Length: > 0 } n ? $" · Next: {n.Replace('T', ' ')}" : "";
            string last = s.Str("last_outcome") is { Length: > 0 } o ? $" · Last: {o}" : "";
            rows.Add(Item("\uE823", s.Str("name") + (enabled ? "" : " (Paused)"), $"{s.Str("command")}\n{when}{next}{last}",
                Ui.Button("Run now", async () => { await server.Call(HttpMethod.Post, $"schedules/{id}/run"); Go("Tasks"); }, true),
                Ui.Button(enabled ? "Pause" : "Resume", async () => { await server.Call(HttpMethod.Put, $"schedules/{id}", new JsonObject { ["enabled"] = !enabled }); Draw(); }),
                Trash($"schedules/{id}")));
        }
        if (error != "" || rows.Count == 1) rows.Add(Ui.Text(error != "" ? error : "No scheduled tasks yet.", opacity: 0.7));
        return rows;
    }

    private async Task<List<UIElement>> MemoryPage()
    {
        var (facts, error) = await server.Get("lists/facts");
        var (notes, _) = await server.Get("lists/app_notes");
        var box = new TextBox { PlaceholderText = "Such as: Eric is my brother, use WhatsApp", FontFamily = Ui.Sora };
        async void Add()
        {
            if (box.Text.Trim() == "") return;
            await server.Call(HttpMethod.Post, "facts", new JsonObject { ["text"] = box.Text.Trim() });
            Draw();
        }
        box.KeyDown += (_, k) => { if (k.Key == Windows.System.VirtualKey.Enter) Add(); };
        var rows = new List<UIElement> { Ui.Text("What Lucky AI remembers about you. It is kept only on this computer and sent to your AI provider with your tasks. Don't save passwords here.", 12, opacity: 0.7), Ui.Line(0, 8, box, Ui.Button("Remember", Add, true)) };
        foreach (var f in facts.List(""))
        {
            int id = f.Int("id");
            rows.Add(Item("\uE77B", f.Str("text"), "", Ui.IconButton("\uE70F", "Change", async () =>
            {
                string text = await Prompt("Change", f.Str("text"), "");
                if (text != "") await server.Call(HttpMethod.Put, $"facts/{id}", new JsonObject { ["text"] = text });
                Draw();
            }), Trash($"lists/facts/{id}")));
        }
        if (notes.List("").Count > 0) rows.Add(Ui.Text("What worked in your apps", 14, true));
        foreach (var n in notes.List("")) rows.Add(Item("\uE82F", n.Str("app"), n.Str("note"), Trash($"lists/app_notes/{n.Int("id")}")));
        if (error != "") rows.Add(Ui.Text(error));
        return rows;
    }

    private async Task<List<UIElement>> PermissionsPage()
    {
        var (data, error) = await server.Get("lists/permissions");
        var rows = new List<UIElement> { Ui.Text("What you allowed with \"Always\". Paying, deleting forever, installing, security settings and messages to people you didn't name always ask, whatever is here.", 12, opacity: 0.7) };
        foreach (var p in data.List(""))
            rows.Add(Item("\uEA18", $"{p.Str("action")} in {p.Str("app")}", p.Str("contact") != "" ? "To " + p.Str("contact") : "", Trash($"lists/permissions/{p.Int("id")}")));
        if (error != "" || rows.Count == 1) rows.Add(Ui.Text(error != "" ? error : "Nothing is always allowed yet.", opacity: 0.7));
        return rows;
    }

    private async Task<List<UIElement>> ReportsPage()
    {
        var rows = new List<UIElement>();
        for (int i = 0; i < 7; i++)
        {
            var day = DateTime.Today.AddDays(-i);
            var (data, error) = await server.Get($"report?day={day:yyyy-MM-dd}");
            if (error != "") return [Ui.Text(error)];
            if (i > 0 && data.Int("total") == 0) continue;
            string name = i == 0 ? "Today" : i == 1 ? "Yesterday" : day.ToString("dddd d MMMM");
            rows.Add(new Border { Padding = new(16, 12, 16, 14), CornerRadius = new(8), Background = Card, BorderBrush = Thin, BorderThickness = new(1), Child = Ui.Column(6, Ui.Text(name, 14, true), Ui.Text(string.Join("\n", data.Str("text").Split('\n').Skip(2)), 12)) });
        }
        return rows;
    }
}
