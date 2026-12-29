"""The report of one day: what was finished, what was not, the cost and a rough guess of the time saved."""
from datetime import date

from . import history

SECONDS_PER_STEP = 12  # a careful person needs about this long for one step; only a rough estimate


def daily(day: str = "") -> dict:
    day = day or date.today().isoformat()
    tasks = [t for t in history.load() if t["time"].startswith(day) and t["outcome"] != "chat"]
    done = [t for t in tasks if t["outcome"] == "done"]
    steps = sum(s.startswith("[ok]") for t in done for s in t["steps"])
    saved = max(0, steps * SECONDS_PER_STEP - 20 * len(done))
    lines = [f"Lucky AI report, {day}", "",
             f"Finished: {len(done)} of {len(tasks)} tasks",
             f"AI cost: ${sum(t['cost'] for t in tasks):.2f}"
             + (" (some models have no known price)" if any(t["unpriced"] for t in tasks) else ""),
             *([f"Time saved, rough estimate: {round(saved / 60)} minutes"] if saved >= 60 else []), ""]
    for title, group in (("Done", done), ("Not finished", [t for t in tasks if t["outcome"] != "done"])):
        if group:
            lines.append(f"{title}:")
            lines += [f"- {t['plan'].get('title') or t['command'][:80]}"
                      + (f": {t['answer'][:200]}" if t["answer"] else "") for t in group]
            lines.append("")
    return {"day": day, "done": len(done), "total": len(tasks), "minutes_saved": round(saved / 60),
            "cost": sum(t["cost"] for t in tasks), "text": "\n".join(lines).strip()}
