"""Makes real Word, Excel and PowerPoint files in a temporary folder with the real programs. Closes only its own files.
Run: python -m tests.office_check"""
import tempfile
import time
from pathlib import Path

from server import config

folder = Path(tempfile.mkdtemp(prefix="lucky-office-"))
config.DATA, config.FILE = folder / "data", folder / "data" / "config.json"
from server.tools import REGISTRY, office  # noqa: E402
from tests.test_tools import FakeJob  # noqa: E402

job, start = FakeJob(), time.monotonic()


def use(name, **a):
    result = REGISTRY[name].run(job, a)
    print(f"{time.monotonic() - start:5.1f}s {name}: {str(result)[:230]}", flush=True)
    return result


try:
    x, w, p = folder / "Sales.xlsx", folder / "Letter.docx", folder / "Talk.pptx"
    r = use("excel_write", path=str(x), start="A1", header=True, rows=[["Item", "Price", "Phone"], ["Lamp", 12.5, "0788123456"], ["Desk", 87.5, None], ["Total", "=SUM(B2:B3)", None]])
    assert r["cells_now"][3].startswith("Total | 100") and "0788123456" in r["cells_now"][1]
    use("excel_write", path=str(x), sheet="Notes", start="B2", rows=[["é ok"]])
    assert "Total | 100" in use("read_file", path=str(x))["text"]
    use("word_write", path=str(w), blocks=[{"kind": "title", "text": "Hello Eric"}, {"kind": "text", "text": "This is a test."}, {"kind": "bullets", "items": ["one", "two"]},
                                           {"kind": "table", "rows": [["Day", "Hours"], ["Mon", "5"]]}, {"kind": "text", "text": "Bye Eric"}])
    assert use("replace_in_document", path=str(w), find="Eric", replace="Ann")["replaced"] == 2
    text = use("read_file", path=str(w))["text"]
    assert "Hello Ann" in text and "Mon | 5" in text and "Bye Ann" in text and "Eric" not in text
    use("slides_write", path=str(p), slides=[{"title": "Plan 2027"}, {"title": "Goals", "bullets": ["Save money", "Travel"], "notes": "Smile"}])
    assert "Save money" in use("read_file", path=str(p))["text"]
    for source in (x, w, p):
        use("save_as_pdf", path=str(source), to=str(folder / f"{source.stem}.pdf"))
    assert "Hello Ann" in use("read_file", path=str(folder / "Letter.pdf"))["text"]
    print("ALL OFFICE CHECKS PASSED")
finally:
    for kind in (".xlsx", ".docx", ".pptx"):
        try:
            app = office._app(kind)
            items = office._items(app, kind)
            for i in range(items.Count, 0, -1):
                item = items.Item(i)
                if str(folder).lower() in str(item.FullName).lower():
                    item.Close(False) if kind != ".pptx" else item.Close()
            if items.Count == 0:
                app.Quit()  # nothing of the user was open in it
        except Exception as error:
            print("closing", kind, type(error).__name__)
