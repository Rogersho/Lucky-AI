using System.Diagnostics;
using System.Net.Http.Headers;
using System.Net.WebSockets;
using System.Text;
using System.Text.Json.Nodes;
using Microsoft.UI.Dispatching;

namespace LuckyAI;

/// <summary>The only link to the Lucky AI server. Everything that clicks, types or thinks happens there.</summary>
internal sealed class Server
{
    private readonly DispatcherQueue ui = DispatcherQueue.GetForCurrentThread();
    private readonly HttpClient http = new() { Timeout = TimeSpan.FromSeconds(100) };
    private readonly SemaphoreSlim sending = new(1);
    private readonly string address = Environment.GetEnvironmentVariable("LUCKY_AI_SERVER") ?? "127.0.0.1:8765";
    private ClientWebSocket? socket;
    private bool closing;

    public static string Root { get; } = FindRoot();
    public Dictionary<int, JsonObject> Tasks { get; } = [];
    public bool Connected { get; private set; }
    public bool ApproveAll { get; private set; }
    public double Today { get; private set; }

    /// <summary>Every message from the server, on the window's own thread.</summary>
    public event Action<string, JsonObject>? Event;
    public event Action? Changed;

    private static string FindRoot()
    {
        for (var folder = new DirectoryInfo(AppContext.BaseDirectory); folder != null; folder = folder.Parent)
            if (File.Exists(Path.Combine(folder.FullName, "server", "__main__.py"))) return folder.FullName;
        return AppContext.BaseDirectory;
    }

    /// <summary>The task the bar talks about: one that needs the user first, then the one that is working.</summary>
    public JsonObject? Main => Tasks.Values.OrderBy(t => t.Str("state") switch
    {
        "needs" => 0, "paused" => 1, "working" => 2, "thinking" => 3, _ => 4,
    }).FirstOrDefault();

    public async void Start(Func<long> window)
    {
        bool started = false;
        while (!closing)
        {
            using var ws = new ClientWebSocket();
            try
            {
                string token = (await File.ReadAllTextAsync(Path.Combine(Environment.GetEnvironmentVariable("LUCKY_AI_DATA") ?? Path.Combine(Root, "data"), "token"))).Trim();
                http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
                ws.Options.SetRequestHeader("Authorization", $"Bearer {token}");
                using var wait = new CancellationTokenSource(4000);
                await ws.ConnectAsync(new Uri($"ws://{address}/ws"), wait.Token);
                socket = ws;
                Connected = true;
                await Send(new() { ["type"] = "hello", ["hwnd"] = window() });
                await Listen();
            }
            catch (Exception e) when (e is WebSocketException or IOException or OperationCanceledException or InvalidOperationException) { }
            finally { socket = null; }
            if (Connected) { Connected = false; started = false; Tasks.Clear(); Changed?.Invoke(); }
            if (closing) return;
            if (!started && !address.EndsWith("test")) { started = true; StartPython(); }
            await Task.Delay(700);
        }
    }

    private static void StartPython()
    {
        string python = Path.Combine(Root, ".venv", "Scripts", "pythonw.exe");
        if (File.Exists(python))
            Process.Start(new ProcessStartInfo(python, "-m server") { WorkingDirectory = Root, UseShellExecute = false });
    }

    private async Task Listen()
    {
        var buffer = new byte[64 * 1024];
        while (socket!.State == WebSocketState.Open)
        {
            using var whole = new MemoryStream();
            WebSocketReceiveResult part;
            do
            {
                part = await socket.ReceiveAsync(buffer, CancellationToken.None);
                if (part.MessageType == WebSocketMessageType.Close) return;
                whole.Write(buffer, 0, part.Count);
            } while (!part.EndOfMessage);
            if (JsonNode.Parse(whole.ToArray()) is JsonObject message) Handle(message);
        }
    }

    private static JsonObject Stamp(JsonObject task)
    {
        task["at"] = (double)Environment.TickCount64;
        return task;
    }

    /// <summary>Working time up to this moment. The server only sends it when something changes.</summary>
    public static double Elapsed(JsonObject task) =>
        task.Num("seconds") + (task.Str("state") is "working" or "thinking" && task.Num("at") > 0 ? (Environment.TickCount64 - task.Num("at")) / 1000 : 0);

    private void Handle(JsonObject message)
    {
        string type = message.Str("type");
        int task = message.Int("task");
        switch (type)
        {
            case "state":
                Tasks.Clear();
                foreach (var item in message.List("tasks")) Tasks[item.Int("id")] = Stamp(item);
                ApproveAll = message.Bool("approve_all");
                break;
            case "task":
                if (message["view"] is JsonObject view) Tasks[task] = Stamp(view);
                break;
            case "finished":
                Tasks.Remove(task);
                break;
            case "approve_all":
                ApproveAll = message.Bool("on");
                break;
        }
        if (message["today"] is JsonObject today) Today = today.Num("cost");
        Event?.Invoke(type, message);
        Changed?.Invoke();
    }

    public async Task Send(JsonObject message)
    {
        if (socket?.State != WebSocketState.Open) return;
        await sending.WaitAsync();
        try { await socket.SendAsync(Encoding.UTF8.GetBytes(message.ToJsonString()), WebSocketMessageType.Text, true, CancellationToken.None); }
        catch (WebSocketException) { }
        finally { sending.Release(); }
    }

    public void Do(string type, params (string, JsonNode?)[] data)
    {
        var message = new JsonObject { ["type"] = type };
        foreach (var (name, value) in data) message[name] = value;
        _ = Send(message);
    }

    /// <summary>A normal request. Returns the answer, or an error text the user can read.</summary>
    public async Task<(JsonNode? Data, string Error)> Call(HttpMethod method, string path, JsonNode? body = null)
    {
        try
        {
            using var request = new HttpRequestMessage(method, $"http://{address}/api/{path}");
            if (body != null) request.Content = new StringContent(body.ToJsonString(), Encoding.UTF8, "application/json");
            using var response = await http.SendAsync(request);
            string text = await response.Content.ReadAsStringAsync();
            JsonNode? data = null;
            try { data = JsonNode.Parse(text); } catch (System.Text.Json.JsonException) { }
            if (response.IsSuccessStatusCode) return (data, "");
            return (null, data?["detail"] is JsonValue detail ? detail.ToString() : "That value is not allowed.");
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException)
        {
            return (null, "Lucky AI's server does not answer. Try again in a moment.");
        }
    }

    public Task<(JsonNode? Data, string Error)> Get(string path) => Call(HttpMethod.Get, path);

    public async Task Quit()
    {
        closing = true;
        await Call(HttpMethod.Post, "shutdown");
    }
}

internal static class Json
{
    public static string Str(this JsonNode? node, string name) => node?[name] is JsonValue v ? v.ToString() : "";
    public static int Int(this JsonNode? node, string name) => node?[name] is JsonValue v && v.TryGetValue(out int i) ? i : (int)node.Num(name);
    public static double Num(this JsonNode? node, string name) => node?[name] is JsonValue v && v.TryGetValue(out double d) ? d : 0;
    public static bool Bool(this JsonNode? node, string name) => node?[name] is JsonValue v && v.TryGetValue(out bool b) && b;
    public static List<JsonObject> List(this JsonNode? node, string name) => ((name == "" ? node : node?[name]) as JsonArray)?.OfType<JsonObject>().ToList() ?? [];
    public static List<string> Texts(this JsonNode? node, string name) => (node?[name] as JsonArray)?.Select(x => x?.ToString() ?? "").ToList() ?? [];
}
