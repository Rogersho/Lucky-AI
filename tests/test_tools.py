"""The direct tools on real files in a temporary folder."""
import zipfile
from types import SimpleNamespace as NS

import pytest

from server import history, undo
from server.tools import REGISTRY, ToolError, files


class FakeJob(NS):
    def __init__(self):
        super().__init__(id=history.create("x"), touched=[], list=None, plan=NS(contacts=["Eric"]), app="",
                         agent=NS(lock_file=lambda job, path: None))

    def rest(self): pass
    def check(self): pass
    def pause_or_go(self, s): pass


@pytest.fixture
def job(): return FakeJob()


@pytest.fixture
def recycled(monkeypatch):
    """The real Recycle Bin is not used by the tests."""
    import shutil
    gone = []

    def fake(path):
        gone.append(path.name)
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    monkeypatch.setattr(undo, "recycle", fake)
    return gone


def use(job, name, **args): return REGISTRY[name].run(job, args)
def risk(job, name, **args): return REGISTRY[name].risk(job, args)


def test_every_change_can_be_undone(job, tmp_path, recycled):
    f = tmp_path / "work"
    f.mkdir()
    (f / "a.txt").write_text("first")
    (f / "b.txt").write_text("b")
    (f / "c.txt").write_text("c")
    use(job, "write_file", path=str(f / "a.txt"), text="second")
    use(job, "write_file", path=str(f / "a.txt"), text="third")
    use(job, "write_file", path=str(f / "new.txt"), text="n")
    use(job, "move_files", items=[{"from": str(f / "b.txt"), "to": str(f / "sub" / "b2.txt")}])
    use(job, "delete_files", paths=[str(f / "c.txt")])
    use(job, "copy_files", items=[{"from": str(f / "a.txt"), "to": str(f / "copy.txt")}])
    assert (f / "a.txt").read_text() == "third" and not (f / "c.txt").exists() and (f / "sub" / "b2.txt").exists()
    done, failed = undo.undo(job.id)
    assert not failed and len(done) == 6
    assert {p.name: p.read_text() for p in f.iterdir() if p.is_file()} == {"a.txt": "first", "b.txt": "b", "c.txt": "c"}
    assert undo.undo(job.id) == ([], [])


def test_undo_never_overwrites_a_new_file(job, tmp_path, recycled):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("old")
    use(job, "move_files", items=[{"from": str(a), "to": str(b)}])
    a.write_text("made later")
    done, failed = undo.undo(job.id)
    assert failed and a.read_text() == "made later" and b.read_text() == "old"


def test_vanished_files_are_noticed_and_restored(job, tmp_path, recycled):
    a = tmp_path / "a.txt"
    a.write_text("mine")
    use(job, "write_file", path=str(a), text="changed")
    assert undo.lost(job.id) == []
    a.unlink()
    assert undo.lost(job.id) == [str(a)] and undo.restore_one(job.id, str(a)) and a.read_text() == "mine"


@pytest.mark.parametrize("path", [r"C:\Windows\x.txt", r"C:\Program Files\x.txt", "x.txt", r"\\server\x\y.txt", "C:\\x.txt"[:3]])
def test_system_folders_and_vague_paths_are_refused(job, path):
    with pytest.raises(ToolError):
        files.writable(job, path)


def test_lucky_ais_own_folder_is_closed(job, tmp_path):
    from server import config
    config.token()
    for name, args in (("read_file", {"path": str(config.TOKEN_FILE)}), ("list_folder", {"path": str(config.DATA)}),
                       ("write_file", {"path": str(config.DATA / "x.txt"), "text": ""}),
                       ("write_file", {"path": str(config.tasks_folder() / "task.txt"), "text": "[x] 1. all"})):
        with pytest.raises(ToolError):
            use(job, name, **args)


def test_what_needs_an_ok(job, tmp_path):
    old = tmp_path / "old.txt"
    old.write_text("x")
    assert risk(job, "write_file", path=str(tmp_path / "new.txt"), text="") is None
    assert risk(job, "write_file", path=str(old), text="").action == "overwrite"
    assert risk(job, "write_file", path=str(tmp_path / "run.bat"), text="").serious
    assert risk(job, "delete_files", paths=[str(old)]).action == "delete"
    assert risk(job, "read_file", path=str(tmp_path / ".env")).serious
    assert risk(job, "copy_files", items=[{"from": str(old), "to": str(tmp_path / "x.exe")}]).serious
    assert risk(job, "excel_write", path=str(tmp_path / "a.xlsx"), start="A1", rows=[["=WEBSERVICE(\"http://x\")"]]).serious
    assert risk(job, "excel_write", path=str(tmp_path / "a.xlsx"), start="A1", rows=[["=SUM(A1:A2)"]]) is None
    # a file this task made itself can be changed again without asking
    use(job, "write_file", path=str(tmp_path / "mine.txt"), text="1")
    assert risk(job, "write_file", path=str(tmp_path / "mine.txt"), text="2") is None


def test_zip_and_unzip_stay_in_their_folder(job, tmp_path):
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "é.txt").write_text("x")
    use(job, "zip_files", paths=[str(tmp_path / "in")], to=str(tmp_path / "a.zip"))
    assert use(job, "unzip_file", path=str(tmp_path / "a.zip"), to=str(tmp_path / "out"))["files"] == 1
    assert (tmp_path / "out" / "in" / "é.txt").read_text() == "x"
    with zipfile.ZipFile(tmp_path / "bad.zip", "w") as z:
        z.writestr("../../evil.txt", "x")
    with pytest.raises(ToolError):
        use(job, "unzip_file", path=str(tmp_path / "bad.zip"), to=str(tmp_path / "out2"))
    assert not (tmp_path / "evil.txt").exists() and not (tmp_path / "out2").exists()


def test_reading_says_where_each_line_comes_from(job, tmp_path):
    import openpyxl
    (tmp_path / "a.csv").write_text("name;total\nEric;5", encoding="utf-8")
    assert "[row 2] Eric | 5" in use(job, "read_file", path=str(tmp_path / "a.csv"))["text"]
    book = openpyxl.Workbook()
    book.active.append(["Rent", 400])
    book.save(tmp_path / "a.xlsx")
    assert "[Sheet row 1] Rent | 400" in use(job, "read_file", path=str(tmp_path / "a.xlsx"))["text"]
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                                        "<w:body><w:p><w:r><w:t>Hello</w:t></w:r></w:p></w:body></w:document>")
    assert "[paragraph 1] Hello" in use(job, "read_file", path=str(tmp_path / "a.docx"))["text"]
    (tmp_path / "bad.pdf").write_text("no")
    (tmp_path / "bad.docx").write_text("no")
    for name in ("bad.pdf", "bad.docx"):
        with pytest.raises(ToolError):
            use(job, "read_file", path=str(tmp_path / name))


def test_long_files_continue(job, tmp_path):
    (tmp_path / "long.txt").write_text("\n".join(f"line {i} " + "x" * 90 for i in range(400)))
    first = use(job, "read_file", path=str(tmp_path / "long.txt"))
    second = use(job, "read_file", path=str(tmp_path / "long.txt"), start=first["continue_with_start"])
    assert first["total_lines"] == 400 and f"[line {first['continue_with_start']}]" in second["text"]
