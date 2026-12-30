using System.Text.Json.Nodes;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;

namespace LuckyAI;

/// <summary>Rows like the Windows 11 settings. Every change is saved at once by the server.</summary>
public sealed partial class DashboardWindow
{
    private readonly HashSet<string> unfolded = ["AI provider"];

    private async Task Save(JsonObject change)
    {
        var (_, error) = await server.Call(HttpMethod.Put, "settings", change);
        if (error != "") await Message("Not saved", error);
        settingsChanged();
        Draw();
    }

    private Expander Fold(string glyph, string title, string text, params UIElement[] items)
    {
        var fold = new Expander
        {
            Header = Ui.Row(14, Ui.Icon(glyph, 17), Ui.Column(2, Ui.Text(title, 13, false, 1, 1), Ui.Text(text, 11, opacity: 0.7, lines: 1))),
            Content = Ui.Column(12, items), IsExpanded = unfolded.Contains(title), HorizontalAlignment = HorizontalAlignment.Stretch,
            HorizontalContentAlignment = HorizontalAlignment.Stretch, CornerRadius = new(8),
        };
        ((StackPanel)fold.Header).Margin = new(0, 12, 0, 12);
        AutomationProperties.SetName(fold, title);
        fold.Expanding += (_, _) => unfolded.Add(title);
        fold.Collapsed += (_, _) => unfolded.Remove(title);
        return fold;
    }

    private static TextBox Box(string header, string text, string hint = "") => new() { Header = header, Text = text, PlaceholderText = hint, FontFamily = Ui.Sora, FontSize = 13 };

    private static ComboBox Choice(string header, IEnumerable<(string Value, string Text)> options, string now, Action<string> changed)
    {
        var box = new ComboBox { Header = header, FontFamily = Ui.Sora, FontSize = 13, HorizontalAlignment = HorizontalAlignment.Stretch };
        foreach (var (value, text) in options) box.Items.Add(new ComboBoxItem { Content = text, Tag = value, IsSelected = value == now });
        box.SelectionChanged += (_, _) => { if (box.SelectedItem is ComboBoxItem { Tag: string value } && value != now) changed(value); };
        return box;
    }

    private static ToggleSwitch Switch(string header, bool now, Action<bool> changed)
    {
        var item = new ToggleSwitch { Header = header, IsOn = now, FontFamily = Ui.Sora, FontSize = 13 };
        item.Toggled += (_, _) => changed(item.IsOn);
        return item;
    }

    private async Task<List<UIElement>> SettingsPage()
    {
        var (data, error) = await server.Get("config");
        if (data?["settings"] is not JsonObject s) return [Ui.Text(error)];
        var providers = (JsonObject)data["providers"]!;
        string active = data.Str("active");
        var p = providers[active];

        // AI provider
        var model = Box("Model", p.Str("model"));
        var address = Box("Address", p.Str("base_url"));
        var key = new PasswordBox { Header = "API key", PlaceholderText = p.Bool("has_key") ? "Saved in Windows. Type a new one to replace it" : "Paste your key", FontFamily = Ui.Sora, FontSize = 13 };
        var result = Ui.Text("", 12, opacity: 0.8);
        async Task<bool> SaveProvider()
        {
            var body = new JsonObject { ["label"] = p.Str("label"), ["kind"] = p.Str("kind"), ["model"] = model.Text.Trim(), ["needs_key"] = p.Bool("needs_key"), ["base_url"] = address.Text.Trim() };
            var (_, problem) = await server.Call(HttpMethod.Put, $"providers/{active}", body);
            if (problem == "" && key.Password.Trim() != "") (_, problem) = await server.Call(HttpMethod.Put, $"providers/{active}/key", new JsonObject { ["key"] = key.Password.Trim() });
            key.Password = "";
            result.Text = problem != "" ? problem : "Saved.";
            return problem == "";
        }
        var provider = new List<UIElement>
        {
            Choice("Provider", providers.Select(x => (x.Key, x.Value.Str("label"))), active, async v => { await server.Call(HttpMethod.Put, "active", new JsonObject { ["provider"] = v }); Draw(); }),
            model,
        };
        if (p.Str("kind") == "openai") provider.Add(address);
        provider.Add(key);
        provider.Add(Ui.Row(8, Ui.Button("Save", async () => await SaveProvider(), true), Ui.Button("Test", async () =>
        {
            if (!await SaveProvider()) return;
            result.Text = "Testing…";
            var (answer, problem) = await server.Call(HttpMethod.Post, $"providers/{active}/test");
            result.Text = problem != "" ? problem : answer.Str("message");
        }), result));

        // A second model
        var brain = Box("Model for planning and checking", s.Str("brain_model"), "Empty = the same model that clicks");
        var brainFrom = Choice("Provider for planning and checking", providers.Select(x => (x.Key, x.Value.Str("label"))).Prepend(("", "The same provider")), s.Str("brain_provider"), v => _ = Save(new() { ["brain_provider"] = v }));

        // Keys, limits, folder and private apps
        var stop = Box("Stop", s.Str("key_stop"));
        var pause = Box("Pause and continue", s.Str("key_pause"));
        NumberBox Number(string header, string name, double most) => new() { Header = header, Value = s.Num(name), Minimum = 0, Maximum = most, FontFamily = Ui.Sora, SpinButtonPlacementMode = NumberBoxSpinButtonPlacementMode.Inline, SmallChange = name == "task_minutes" ? 10 : 0.5, Tag = name };
        NumberBox minutes = Number("Minutes for one task, then ask me", "task_minutes", 1440), taskCost = Number("Dollars for one task, then ask me", "task_cost", 100), dayCost = Number("Dollars for one day, then ask me", "day_cost", 1000);
        double Value(NumberBox box) => double.IsNaN(box.Value) ? 0 : box.Value;
        var apps = new TextBox { Text = string.Join("\r", s.Texts("private_apps")), AcceptsReturn = true, MinHeight = 90, PlaceholderText = "One per line, such as:\rMy Bank\r1Password", FontFamily = Ui.Sora, FontSize = 13 };
        var folder = Box("Folder", s.Str("folder"), data.Str("tasks_folder"));

        // Telegram
        var (tg, _) = await server.Get("telegram");
        var note = Ui.Text(tg.Str("problem"), 12, opacity: 0.8);
        var phone = new List<UIElement>();
        if (!tg.Bool("on"))
        {
            var bot = new PasswordBox { Header = "Bot token", PlaceholderText = "Paste the token from BotFather", FontFamily = Ui.Sora, FontSize = 13 };
            phone.Add(Ui.Text("1. In Telegram, open @BotFather, send /newbot and choose a name.\n2. BotFather sends you a token. Paste it here.\nThe token is the key to your bot. It is kept in Windows, and you should not show it to anyone.", 12, opacity: 0.7));
            phone.Add(bot);
            phone.Add(Ui.Row(8, Ui.Button("Connect", async () =>
            {
                note.Text = "Connecting…";
                var (_, problem) = await server.Call(HttpMethod.Put, "telegram", new JsonObject { ["key"] = bot.Password.Trim() });
                bot.Password = "";
                if (problem != "") note.Text = problem; else Draw();
            }, true), note));
        }
        else
        {
            if (tg.Str("linked") == "")
            {
                phone.Add(Ui.Text($"One step left: link your own Telegram. Press the button, or send this code to @{tg.Str("bot")} from your phone. It works once, for 15 minutes.", 12, opacity: 0.7));
                phone.Add(new TextBox { Text = tg.Str("code"), IsReadOnly = true, FontFamily = Ui.Sora, FontSize = 18, Header = "Code" });
                phone.Add(Ui.Button("Open Telegram", () => _ = Windows.System.Launcher.LaunchUriAsync(new Uri(tg.Str("link"))), true));
            }
            else phone.Add(Ui.Text($"@{tg.Str("bot")} only listens to {tg.Str("linked")}. Approvals from there count like yours here, so keep your phone locked. What it sends goes through Telegram's servers.", 12, opacity: 0.7));
            if (tg.Str("problem") != "") phone.Add(note);
            var row = new List<Button>();
            if (tg.Str("linked") != "") row.Add(Ui.Button("Unlink this phone", async () => { await server.Call(HttpMethod.Delete, "telegram"); Draw(); }));
            row.Add(Ui.Button("Remove the bot", async () => { await server.Call(HttpMethod.Delete, "telegram?token=true"); Draw(); }));
            phone.Add(Ui.Row(8, [.. row]));
        }

        return
        [
            Fold("\uE945", "AI provider", $"{p.Str("label")}, {p.Str("model")}", [.. provider]),
            Fold("\uEA80", "Two AI models", s.Str("brain_model") == "" ? "One model does everything" : $"{s.Str("brain_model")} plans and checks",
                Ui.Text("A stronger model can plan and check, while a fast, cheap one clicks. It costs more.", 12, opacity: 0.7), brainFrom, brain, Ui.Button("Save", () => _ = Save(new() { ["brain_model"] = brain.Text.Trim() }), true)),
            Fold("\uE765", "Stop and pause keys", $"{s.Str("key_stop")} and {s.Str("key_pause")}", stop, pause, Ui.Button("Save", () => _ = Save(new() { ["key_stop"] = stop.Text.Trim(), ["key_pause"] = pause.Text.Trim() }), true)),
            Fold("\uE8EA", "Telegram", !tg.Bool("on") ? "Not connected" : tg.Str("problem") != "" ? tg.Str("problem") : tg.Str("linked") == "" ? "Waiting for your phone" : $"Linked to {tg.Str("linked")}", [.. phone]),
            Fold("\uEA18", "Approvals", s.Str("mode") == "careful" ? "Ask before everything risky" : "Ask only for serious things",
                Choice("When to ask", [("careful", "Ask before everything risky"), ("serious", "Ask only for serious things")], s.Str("mode"), v => _ = Save(new() { ["mode"] = v })),
                Ui.Text("Serious things always ask: paying, deleting forever, installing, security settings, and messages to people you didn't name.", 12, opacity: 0.7)),
            Fold("\uE7B3", "What you see", $"Speed: {s.Str("speed")}",
                Choice("Speed", [("slow", "Slow, easy to follow"), ("normal", "Normal"), ("fast", "Fast")], s.Str("speed"), v => _ = Save(new() { ["speed"] = v })),
                Choice("Size of the cat", [("0.85", "Small"), ("1", "Normal"), ("1.25", "Large")], s.Num("cat_size").ToString(System.Globalization.CultureInfo.InvariantCulture), v => _ = Save(new() { ["cat_size"] = double.Parse(v, System.Globalization.CultureInfo.InvariantCulture) })),
                Switch("Border around the screen while it works", s.Bool("border"), v => _ = Save(new() { ["border"] = v })),
                Switch("Outline and label before each click", s.Bool("labels"), v => _ = Save(new() { ["labels"] = v })),
                Switch("Show pressed keys", s.Bool("keys"), v => _ = Save(new() { ["keys"] = v }))),
            Fold("\uE8C7", "Time and cost limits", $"${s.Num("task_cost"):0.00} per task, ${s.Num("day_cost"):0.00} per day", minutes, taskCost, dayCost, Ui.Text("0 means no limit.", 11, opacity: 0.7),
                Ui.Button("Save", () => _ = Save(new() { ["task_minutes"] = (int)Value(minutes), ["task_cost"] = Value(taskCost), ["day_cost"] = Value(dayCost) }), true)),
            Fold("\uE72E", "Private apps", s.Texts("private_apps").Count == 0 ? "None yet" : $"{s.Texts("private_apps").Count} apps it may never look at",
                Ui.Text("Lucky AI never opens, reads or photographs windows and pages with these words in their name.", 12, opacity: 0.7), apps,
                Ui.Button("Save", () => _ = Save(new() { ["private_apps"] = new JsonArray([.. apps.Text.Split('\r', '\n').Select(a => a.Trim()).Where(a => a != "").Select(a => (JsonNode)a)]) }), true)),
            Fold("\uE838", "Checklist folder", data.Str("tasks_folder"), folder, Ui.Row(8, Ui.Button("Save", () => _ = Save(new() { ["folder"] = folder.Text.Trim() }), true), Ui.Button("Open", () => FloatWindow.OpenFile(data.Str("tasks_folder"))))),
            Fold("\uE81C", "History", "Delete the list of tasks", Ui.Text("Deletes every task and its steps from this computer. Your files stay.", 12, opacity: 0.7),
                Ui.Button("Delete all tasks", async () => { if (await Message("Delete all tasks?", "The whole list is deleted. This cannot be undone.", "Delete")) await server.Call(HttpMethod.Delete, "history"); })),
        ];
    }
}
