"""Word, Excel and PowerPoint, exactly and while the app is open, so the user can watch.

Uses the real Office programs. A file that is open already is used where it is."""
import re
import time
from pathlib import Path

import comtypes
import comtypes.client

from .. import undo
from ..safety import Risk
from . import ToolError, tool
from .files import readable, touch, writable, write_risk

TEXT = {"type": "string"}
APPS = {".xlsx": "Excel.Application", ".xlsm": "Excel.Application", ".docx": "Word.Application", ".pptx": "PowerPoint.Application"}
FORMATS = {".xlsx": 51, ".docx": 16, ".pptx": 24}
OUTSIDE = re.compile(r"\b(WEBSERVICE|HYPERLINK|IMAGE|RTD|DDE|CALL|REGISTER\.ID|EXEC)\s*\(|^=.*\|", re.I)


def _app(kind: str):
    name = APPS[kind]
    try:
        app = comtypes.client.GetActiveObject(name, dynamic=True)
    except OSError:
        try:
            app = comtypes.client.CreateObject(name, dynamic=True)
        except OSError as error:
            raise ToolError(f"{name.split('.')[0]} is not installed, or it did not start.") from error
    app.Visible = True
    return app


def _items(app, kind):
    return {"E": lambda: app.Workbooks, "W": lambda: app.Documents, "P": lambda: app.Presentations}[APPS[kind][0]]()


def _open(path: Path, create: bool):
    """The open document, or a new one. Office answers slowly at the start, so it gets a few tries."""
    kind = path.suffix.lower()
    if kind not in APPS:
        raise ToolError("The name must end in .xlsx, .docx or .pptx.")
    for attempt in range(6):
        try:
            app = _app(kind)
            items = _items(app, kind)
            for i in range(1, items.Count + 1):
                item = items.Item(i)
                if str(item.FullName).lower() == str(path).lower():
                    return app, item
            if path.exists():
                return app, items.Open(str(path))
            if not create:
                raise ToolError(f"{path} does not exist.")
            path.parent.mkdir(parents=True, exist_ok=True)
            item = items.Add()
            item.SaveAs(str(path), FORMATS[kind])
            return app, item
        except comtypes.COMError as error:
            if attempt == 5:
                raise ToolError(_why(error)) from error
            time.sleep(1)


def _why(error) -> str:
    detail = error.details[0] if getattr(error, "details", None) and error.details[0] else ""
    if not detail and error.hresult in (-2147418111, -2147417846):
        detail = "Office is busy. A window or question may be open in it."
    return f"Office says: {detail or error.text or 'the step failed'}"


def _office(function):
    """Office errors become messages the AI can read."""
    def run(job, a):
        try:
            return function(job, a)
        except comtypes.COMError as error:
            raise ToolError(_why(error)) from error
    return run


def _start(job, a, kind: str):
    path = writable(job, a["path"])
    if path.suffix.lower() != kind:
        raise ToolError(f"The name must end in {kind}.")
    undo.before_change(job.id, path)
    app, item = _open(path, True)
    job.made = [*getattr(job, "made", []), str(path)]
    touch(job, path)
    job.app = {"E": "Excel", "W": "Word", "P": "PowerPoint"}[APPS[kind][0]]
    return path, app, item


CELLS = {"type": "array", "items": {"type": "array", "items": {"type": ["string", "number", "boolean", "null"]}},
         "description": "Rows of values. A text that starts with = is a formula."}


def _excel_risk(job, a):
    if OUTSIDE.search("\n".join(str(v) for row in a.get("rows") or [] for v in row if isinstance(v, str))):
        return Risk("submit", "Write an Excel formula that contacts the internet or another program", "excel", serious=True)
    return write_risk(job, a["path"])


@tool("excel_write", "Create an Excel file or change cells in it, in the real Excel window. Writes values and formulas.",
      {"path": TEXT, "sheet": {"type": "string", "description": "Empty for the first sheet. A new name adds a sheet."},
       "start": {"type": "string", "description": "The first cell, such as A1."}, "rows": CELLS,
       "header": {"type": "boolean", "description": "Make the first row bold and fit the columns."}},
      ["path", "start", "rows"], risk=_excel_risk)
@_office
def excel_write(job, a):
    rows = a.get("rows") or []
    if not rows or not all(isinstance(r, list) for r in rows) or not re.fullmatch(r"[A-Za-z]{1,3}[1-9]\d{0,6}", str(a["start"])):
        raise ToolError("rows must be a list of rows, and start a cell such as A1.")
    path, app, book = _start(job, a, ".xlsx")
    name = str(a.get("sheet") or "").strip()
    names = [book.Worksheets.Item(i).Name for i in range(1, book.Worksheets.Count + 1)]
    if not name:
        sheet = book.Worksheets.Item(1)
    elif match := next((n for n in names if n.lower() == name.lower()), None):
        sheet = book.Worksheets.Item(match)
    else:
        sheet = book.Worksheets.Add()
        sheet.Name = name[:31]
    sheet.Activate()
    corner = sheet.Range(str(a["start"]))
    top, left, width = corner.Row, corner.Column, max(len(r) for r in rows)
    for r, row in enumerate(rows):
        job.rest()
        for c, value in enumerate(row):
            if value is None:
                continue
            cell = sheet.Cells.Item(top + r, left + c)
            if isinstance(value, str) and value.startswith("="):
                cell.Formula = value
            else:
                if isinstance(value, str) and re.fullmatch(r"0\d+|\+\d{6,}|\d{12,}", value):
                    cell.NumberFormat = "@"  # phone numbers and codes keep their zeros
                cell.Value2 = value
    if a.get("header"):
        sheet.Range(sheet.Cells.Item(top, left), sheet.Cells.Item(top, left + width - 1)).Font.Bold = True
        sheet.Range(sheet.Cells.Item(top, left), sheet.Cells.Item(top + len(rows) - 1, left + width - 1)).Columns.AutoFit()
    app.Calculate()
    book.Save()
    return {"saved": str(path), "sheet": sheet.Name, "cells_now": _cells(sheet, top, left, min(len(rows), 40), width)}


def _cells(sheet, top, left, height, width) -> list[str]:
    return [" | ".join(str(sheet.Cells.Item(top + r, left + c).Text) for c in range(width)) for r in range(height)]


@tool("word_write", "Create a Word document or add to it, in the real Word window.",
      {"path": TEXT, "blocks": {"type": "array", "description": "The content, in order.", "items": {"type": "object", "properties": {
          "kind": {"type": "string", "enum": ["title", "heading", "text", "bullets", "numbers", "table"]}, "text": TEXT,
          "items": {"type": "array", "items": TEXT, "description": "For bullets and numbers."},
          "rows": {"type": "array", "items": {"type": "array", "items": TEXT}, "description": "For a table; the first row is the header."}},
          "required": ["kind"]}},
       "replace_all": {"type": "boolean", "description": "True to remove the old content first."}},
      ["path", "blocks"], risk=lambda job, a: write_risk(job, a["path"]))
@_office
def word_write(job, a):
    path, app, document = _start(job, a, ".docx")
    if a.get("replace_all"):
        document.Content.Delete()
    styles = {"title": -63, "heading": -2, "text": -1, "bullets": -49, "numbers": -50}

    def add(text, kind):
        document.Content.InsertAfter(str(text))
        paragraph = document.Paragraphs.Item(document.Paragraphs.Count)
        paragraph.Range.Style = styles[kind]
        document.Content.InsertParagraphAfter()
    for block in a.get("blocks") or []:
        job.rest()
        kind = block.get("kind")
        if kind in ("bullets", "numbers"):
            for item in block.get("items") or []:
                add(item, kind)
        elif kind == "table" and block.get("rows"):
            rows = block["rows"]
            width = max(len(r) for r in rows)
            last = document.Paragraphs.Item(document.Paragraphs.Count).Range
            last.Style = styles["text"]
            table = document.Tables.Add(last, len(rows), width)
            table.Borders.Enable = True
            for r, row in enumerate(rows, 1):
                for c, value in enumerate(row, 1):
                    table.Cell(r, c).Range.Text = str(value)
            table.Rows.Item(1).Range.Font.Bold = True
            document.Content.InsertParagraphAfter()
        elif kind in styles:
            for line in str(block.get("text", "")).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
                add(line, kind)
    document.Save()
    return {"saved": str(path), "words": document.ComputeStatistics(0), "pages": document.ComputeStatistics(2)}


@tool("replace_in_document", "Replace words everywhere in a Word document.", {"path": TEXT, "find": TEXT, "replace": TEXT},
      risk=lambda job, a: write_risk(job, a["path"]))
@_office
def replace_in_document(job, a):
    readable(a["path"])
    if not str(a["find"]) or max(len(str(a["find"])), len(str(a["replace"]))) > 250:
        raise ToolError("find and replace must have 1 to 250 characters.")
    path, app, document = _start(job, a, ".docx")
    before = str(document.Content.Text).count(str(a["find"]))
    document.Content.Find.Execute(str(a["find"]), True, False, False, False, False, True, 0, False, str(a["replace"]), 2)
    document.Save()
    return {"saved": str(path), "replaced": before}


@tool("slides_write", "Create a PowerPoint file or add slides to it, in the real PowerPoint window.",
      {"path": TEXT, "slides": {"type": "array", "items": {"type": "object", "properties": {
          "title": TEXT, "bullets": {"type": "array", "items": TEXT}, "notes": TEXT}, "required": ["title"]}}},
      risk=lambda job, a: write_risk(job, a["path"]))
@_office
def slides_write(job, a):
    path, app, show = _start(job, a, ".pptx")
    for slide in a.get("slides") or []:
        job.rest()
        n = show.Slides.Count + 1
        page = show.Slides.Add(n, 1 if n == 1 and not slide.get("bullets") else 2)
        page.Shapes.Item(1).TextFrame.TextRange.Text = str(slide.get("title", ""))
        if slide.get("bullets"):
            page.Shapes.Item(2).TextFrame.TextRange.Text = "\r".join(str(b) for b in slide["bullets"])
        if slide.get("notes"):
            page.NotesPage.Shapes.Placeholders.Item(2).TextFrame.TextRange.Text = str(slide["notes"])
    show.Save()
    return {"saved": str(path), "slides": show.Slides.Count}


@tool("save_as_pdf", "Make a PDF from a Word, Excel or PowerPoint file.", {"path": TEXT, "to": TEXT},
      risk=lambda job, a: write_risk(job, a["to"]))
@_office
def save_as_pdf(job, a):
    source, target = readable(a["path"]), writable(job, a["to"])
    if target.suffix.lower() != ".pdf":
        raise ToolError("The new name must end in .pdf.")
    undo.before_change(job.id, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    app, item = _open(source, False)
    if APPS[source.suffix.lower()][0] == "E":
        item.ExportAsFixedFormat(0, str(target))
    elif APPS[source.suffix.lower()][0] == "W":
        item.ExportAsFixedFormat(str(target), 17)
    else:
        item.SaveCopyAs(str(target), 32)
    touch(job, target)
    return {"saved": str(target)}
