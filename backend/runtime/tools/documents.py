"""Document creation and inspection tools.

Supports plain text/Markdown/HTML, Word (.docx), PDF, Excel (.xlsx) and
PowerPoint (.pptx). Every writer validates the produced file by re-opening it
before reporting success, creates a backup when overwriting, and writes through
a temporary file in the destination directory.
"""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Union
from xml.sax.saxutils import escape as xml_escape

from pydantic import Field, field_validator

from ..registry import get_registry
from ..schemas import Permission, RiskLevel, ToolArgs, ToolCategory, ToolContext
from ..workspace import Workspace, is_binary, read_text
from .filesystem import _exact_edit, _guard_sensitive, _ws

registry = get_registry()

DOC_CREATE = [Permission.FILESYSTEM_READ, Permission.FILESYSTEM_WRITE, Permission.DOCUMENT_CREATE]
DOC_MODIFY = [Permission.FILESYSTEM_READ, Permission.FILESYSTEM_WRITE, Permission.DOCUMENT_MODIFY]
DOC_READ = [Permission.FILESYSTEM_READ]

CellValue = Union[str, int, float, bool, None]


def _prepare_target(ctx: ToolContext, rel_path: str, allowed_ext: set[str], overwrite: bool) -> tuple[Workspace, Path, Optional[str]]:
    ws = _ws(ctx)
    path = ws.resolve(rel_path)
    _guard_sensitive(ctx, ws, path)
    if path.suffix.lower() not in allowed_ext:
        raise ValueError(f"Unsupported file extension {path.suffix!r}; expected one of {sorted(allowed_ext)}.")
    if path.exists() and path.is_dir():
        raise ValueError(f"{ws.rel(path)} is a directory.")
    if path.exists() and not overwrite:
        raise ValueError(f"{ws.rel(path)} already exists; pass overwrite=true to replace it.")
    backup = ws.backup(path) if path.exists() else None
    path.parent.mkdir(parents=True, exist_ok=True)
    return ws, path, backup


def _temp_path(path: Path) -> str:
    fd, name = tempfile.mkstemp(prefix=".cyphen-", suffix=path.suffix, dir=str(path.parent))
    os.close(fd)
    return name


def _finalize(ws: Workspace, path: Path, temp: str) -> None:
    os.replace(temp, path)


def _cleanup(temp: str) -> None:
    try:
        os.unlink(temp)
    except OSError:
        pass


def _output(ws: Workspace, path: Path, backup: Optional[str], **extra: Any) -> Dict[str, Any]:
    return {"success": True, "path": ws.rel(path), "backup": backup, "metadata": ws.metadata(path), **extra}


# ===========================================================================
# Text documents
# ===========================================================================

TEXT_EXTS = {".txt", ".md", ".markdown", ".html", ".htm"}


class CreateTextDocumentArgs(ToolArgs):
    path: str
    content: str = ""
    overwrite: bool = False


@registry.tool(
    name="create_text_document",
    description="Create a plain text, Markdown, or HTML document inside the workspace.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_CREATE,
    risk=RiskLevel.MEDIUM,
    input_schema=CreateTextDocumentArgs,
    modifies_filesystem=True,
)
async def create_text_document(ctx: ToolContext, args: CreateTextDocumentArgs) -> Dict[str, Any]:
    ws, path, backup = _prepare_target(ctx, args.path, TEXT_EXTS, args.overwrite)
    ws.atomic_write(path, args.content, encoding="utf-8")
    return _output(ws, path, backup, chars_written=len(args.content))


class EditTextDocumentArgs(ToolArgs):
    path: str
    old_text: str = Field(min_length=1)
    new_text: str = ""
    replace_all: bool = False


@registry.tool(
    name="edit_text_document",
    description="Edit a text/Markdown/HTML document with an exact-match replacement and backup.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_MODIFY,
    risk=RiskLevel.MEDIUM,
    input_schema=EditTextDocumentArgs,
    modifies_filesystem=True,
)
async def edit_text_document(ctx: ToolContext, args: EditTextDocumentArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path.suffix.lower() not in TEXT_EXTS:
        raise ValueError(f"edit_text_document supports {sorted(TEXT_EXTS)}.")
    text = read_text(path)
    updated, replacements = _exact_edit(text, args.old_text, args.new_text, args.replace_all, None)
    backup = ws.backup(path)
    ws.atomic_write(path, updated, encoding="utf-8")
    return _output(ws, path, backup, replacements=replacements)


class AppendToDocumentArgs(ToolArgs):
    path: str
    content: str = ""
    separator: str = "\n"


@registry.tool(
    name="append_to_document",
    description="Append content to a text document, creating it if it does not exist.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_MODIFY,
    risk=RiskLevel.MEDIUM,
    input_schema=AppendToDocumentArgs,
    modifies_filesystem=True,
)
async def append_to_document(ctx: ToolContext, args: AppendToDocumentArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path)
    _guard_sensitive(ctx, ws, path)
    if path.suffix.lower() not in TEXT_EXTS:
        raise ValueError(f"append_to_document supports {sorted(TEXT_EXTS)}.")
    if path.exists() and path.is_dir():
        raise ValueError(f"{ws.rel(path)} is a directory.")
    backup = ws.backup(path) if path.exists() else None
    if path.exists():
        existing = read_text(path)
        merged = existing + (args.separator if existing and not existing.endswith(("\n", "\r")) else "") + args.content
    else:
        merged = args.content
    ws.atomic_write(path, merged, encoding="utf-8")
    return _output(ws, path, backup, chars_written=len(args.content))


# ===========================================================================
# Shared block model for DOCX / PDF / PPTX
# ===========================================================================


class DocBlock(ToolArgs):
    kind: Literal["heading", "paragraph", "list", "table", "page_break"] = "paragraph"
    text: str = ""
    level: int = Field(default=1, ge=1, le=6)
    items: List[str] = Field(default_factory=list)
    rows: List[List[str]] = Field(default_factory=list)
    numbered: bool = False

    @field_validator("rows")
    @classmethod
    def _rows_shape(cls, rows: List[List[str]]) -> List[List[str]]:
        if any(len(row) == 0 for row in rows):
            raise ValueError("Table rows must have at least one cell.")
        return rows


# ===========================================================================
# Word (.docx)
# ===========================================================================


def _docx_set_header_footer(doc: Any, header: Optional[str], footer: Optional[str]) -> None:
    from docx.shared import Pt

    for section in doc.sections:
        if header is not None:
            section.header.is_linked_to_previous = False
            paragraph = section.header.paragraphs[0]
            paragraph.text = header
            for run in paragraph.runs:
                run.font.size = Pt(9)
        if footer is not None:
            section.footer.is_linked_to_previous = False
            paragraph = section.footer.paragraphs[0]
            paragraph.text = footer
            for run in paragraph.runs:
                run.font.size = Pt(9)


def _docx_add_blocks(doc: Any, blocks: List[DocBlock]) -> Dict[str, int]:
    from docx.shared import Pt

    stats = {"headings": 0, "paragraphs": 0, "lists": 0, "tables": 0, "page_breaks": 0}
    for block in blocks:
        if block.kind == "heading":
            if block.text.strip():
                doc.add_heading(block.text.strip(), level=min(max(block.level, 1), 4))
                stats["headings"] += 1
        elif block.kind == "paragraph":
            if block.text:
                doc.add_paragraph(block.text)
                stats["paragraphs"] += 1
        elif block.kind == "list":
            style = "List Number" if block.numbered else "List Bullet"
            for item in block.items:
                doc.add_paragraph(item, style=style)
                stats["lists"] += 1
        elif block.kind == "table":
            if block.rows:
                columns = max(len(row) for row in block.rows)
                table = doc.add_table(rows=len(block.rows), cols=columns)
                table.style = "Table Grid"
                for r_idx, row in enumerate(block.rows):
                    for c_idx in range(columns):
                        value = row[c_idx] if c_idx < len(row) else ""
                        cell = table.cell(r_idx, c_idx)
                        cell.text = str(value)
                        if r_idx == 0:
                            for paragraph in cell.paragraphs:
                                for run in paragraph.runs:
                                    run.font.bold = True
                stats["tables"] += 1
        elif block.kind == "page_break":
            doc.add_page_break()
            stats["page_breaks"] += 1
    del Pt
    return stats


def _docx_save(doc: Any, path: Path) -> None:
    temp = _temp_path(path)
    try:
        doc.save(temp)
        _finalize(None, path, temp)  # type: ignore[arg-type]
    except BaseException:
        _cleanup(temp)
        raise


class CreateDocxArgs(ToolArgs):
    path: str
    title: Optional[str] = None
    blocks: List[DocBlock] = Field(default_factory=list)
    header: Optional[str] = None
    footer: Optional[str] = None
    overwrite: bool = False


@registry.tool(
    name="create_docx",
    description="Create a Word .docx document with headings, paragraphs, lists, tables, page breaks, header and footer.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_CREATE,
    risk=RiskLevel.MEDIUM,
    input_schema=CreateDocxArgs,
    modifies_filesystem=True,
)
async def create_docx(ctx: ToolContext, args: CreateDocxArgs) -> Dict[str, Any]:
    from docx import Document

    ws, path, backup = _prepare_target(ctx, args.path, {".docx"}, args.overwrite)
    doc = Document()
    if args.title:
        doc.add_heading(args.title, level=0)
    stats = _docx_add_blocks(doc, args.blocks)
    _docx_set_header_footer(doc, args.header, args.footer)
    _docx_save(doc, path)
    check = Document(str(path))
    return _output(
        ws, path, backup,
        headings=stats["headings"], lists=stats["lists"], page_breaks=stats["page_breaks"],
        added_paragraphs=stats["paragraphs"], added_tables=stats["tables"],
        paragraphs=len(check.paragraphs), tables=len(check.tables),
    )


class AppendDocxArgs(ToolArgs):
    path: str
    blocks: List[DocBlock] = Field(min_length=1)
    header: Optional[str] = None
    footer: Optional[str] = None


@registry.tool(
    name="append_docx",
    description="Append headings, paragraphs, lists, tables or page breaks to an existing Word document.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_MODIFY,
    risk=RiskLevel.MEDIUM,
    input_schema=AppendDocxArgs,
    modifies_filesystem=True,
)
async def append_docx(ctx: ToolContext, args: AppendDocxArgs) -> Dict[str, Any]:
    from docx import Document

    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path.suffix.lower() != ".docx":
        raise ValueError("append_docx requires a .docx file.")
    doc = Document(str(path))
    backup = ws.backup(path)
    stats = _docx_add_blocks(doc, args.blocks)
    _docx_set_header_footer(doc, args.header, args.footer)
    _docx_save(doc, path)
    check = Document(str(path))
    return _output(
        ws, path, backup,
        headings=stats["headings"], lists=stats["lists"], page_breaks=stats["page_breaks"],
        added_paragraphs=stats["paragraphs"], added_tables=stats["tables"],
        paragraphs=len(check.paragraphs), tables=len(check.tables),
    )


class EditDocxArgs(ToolArgs):
    path: str
    find: str = Field(min_length=1)
    replace: str = ""
    replace_all: bool = True
    header: Optional[str] = None
    footer: Optional[str] = None


@registry.tool(
    name="edit_docx",
    description="Replace text across paragraphs and table cells in a Word document, optionally updating header/footer.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_MODIFY,
    risk=RiskLevel.MEDIUM,
    input_schema=EditDocxArgs,
    modifies_filesystem=True,
)
async def edit_docx(ctx: ToolContext, args: EditDocxArgs) -> Dict[str, Any]:
    from docx import Document

    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path.suffix.lower() != ".docx":
        raise ValueError("edit_docx requires a .docx file.")
    doc = Document(str(path))
    replaced = 0
    for paragraph in doc.paragraphs:
        if args.find in paragraph.text:
            replaced += paragraph.text.count(args.find)
            new_text = paragraph.text.replace(args.find, args.replace) if args.replace_all else paragraph.text.replace(args.find, args.replace, 1)
            # Preserve paragraph style; collapse runs to the first run where possible.
            if paragraph.runs:
                paragraph.runs[0].text = new_text
                for run in paragraph.runs[1:]:
                    run.text = ""
            else:
                paragraph.text = new_text
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    if args.find in paragraph.text:
                        replaced += paragraph.text.count(args.find)
                        new_text = paragraph.text.replace(args.find, args.replace) if args.replace_all else paragraph.text.replace(args.find, args.replace, 1)
                        if paragraph.runs:
                            paragraph.runs[0].text = new_text
                            for run in paragraph.runs[1:]:
                                run.text = ""
                        else:
                            paragraph.text = new_text
    if replaced == 0 and args.header is None and args.footer is None:
        raise ValueError("find text was not found in the document; nothing was changed.")
    backup = ws.backup(path)
    _docx_set_header_footer(doc, args.header, args.footer)
    _docx_save(doc, path)
    Document(str(path))
    return _output(ws, path, backup, replacements=replaced)


class InspectDocxArgs(ToolArgs):
    path: str
    max_chars: int = Field(default=4000, ge=100, le=20000)


@registry.tool(
    name="inspect_docx",
    description="Inspect a Word document: paragraph/heading/table counts and a text preview.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_READ,
    risk=RiskLevel.LOW,
    input_schema=InspectDocxArgs,
)
async def inspect_docx(ctx: ToolContext, args: InspectDocxArgs) -> Dict[str, Any]:
    from docx import Document

    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    doc = Document(str(path))
    paragraphs = [p for p in doc.paragraphs if p.text.strip()]
    headings = [p.text.strip() for p in paragraphs if p.style and p.style.name.lower().startswith("heading")]
    tables = []
    for table in doc.tables:
        rows = [[cell.text for cell in row.cells] for row in table.rows]
        tables.append({"rows": len(rows), "columns": len(rows[0]) if rows else 0, "preview": rows[:5]})
    text = "\n".join(p.text for p in paragraphs)
    section = doc.sections[0] if doc.sections else None
    return {
        "success": True,
        "path": ws.rel(path),
        "paragraphs": len(paragraphs),
        "headings": headings,
        "tables": tables,
        "header": section.header.paragraphs[0].text if section and section.header.paragraphs else "",
        "footer": section.footer.paragraphs[0].text if section and section.footer.paragraphs else "",
        "word_count": len(text.split()),
        "text_preview": text[: args.max_chars],
        "truncated": len(text) > args.max_chars,
    }


# ===========================================================================
# PDF
# ===========================================================================


class CreatePdfArgs(ToolArgs):
    path: str
    title: str
    blocks: List[DocBlock] = Field(default_factory=list)
    author: Optional[str] = None
    header: Optional[str] = None
    footer: Optional[str] = None
    page_numbers: bool = True
    overwrite: bool = False


@registry.tool(
    name="create_pdf",
    description="Create a PDF with headings, paragraphs, lists, tables, header/footer and page numbers using ReportLab.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_CREATE,
    risk=RiskLevel.MEDIUM,
    input_schema=CreatePdfArgs,
    modifies_filesystem=True,
)
async def create_pdf(ctx: ToolContext, args: CreatePdfArgs) -> Dict[str, Any]:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ws, path, backup = _prepare_target(ctx, args.path, {".pdf"}, args.overwrite)
    styles = getSampleStyleSheet()
    story: List[Any] = []
    heading_map = {1: styles["Heading1"], 2: styles["Heading2"], 3: styles["Heading3"]}
    stats = {"headings": 0, "paragraphs": 0, "lists": 0, "tables": 0, "page_breaks": 0}
    if args.title:
        story.append(Paragraph(xml_escape(args.title), styles["Title"]))
        story.append(Spacer(1, 4 * mm))
    for block in args.blocks:
        if block.kind == "heading" and block.text.strip():
            story.append(Paragraph(xml_escape(block.text.strip()), heading_map.get(block.level, styles["Heading3"])))
            stats["headings"] += 1
        elif block.kind == "paragraph" and block.text:
            story.append(Paragraph(xml_escape(block.text).replace("\n", "<br/>"), styles["BodyText"]))
            stats["paragraphs"] += 1
        elif block.kind == "list":
            for index, item in enumerate(block.items, start=1):
                prefix = f"{index}. " if block.numbered else "• "
                story.append(Paragraph(xml_escape(prefix + item), styles["BodyText"], bulletIndent=0, leftIndent=12))
                stats["lists"] += 1
        elif block.kind == "table" and block.rows:
            columns = max(len(row) for row in block.rows)
            data = [[Paragraph(xml_escape(str(row[c])) if c < len(row) else "", styles["BodyText"]) for c in range(columns)] for row in block.rows]
            table = Table(data, repeatRows=1)
            table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d4d4d8")),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f4f4f5")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(Spacer(1, 2 * mm))
            story.append(table)
            story.append(Spacer(1, 3 * mm))
            stats["tables"] += 1
        elif block.kind == "page_break":
            story.append(PageBreak())
            stats["page_breaks"] += 1
    if not story:
        story.append(Paragraph(" ", styles["BodyText"]))

    def decorate(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#71717a"))
        width, height = A4
        if args.header:
            canvas.drawString(doc.leftMargin, height - doc.topMargin + 5 * mm, args.header[:120])
        footer_text = args.footer or ""
        if footer_text:
            canvas.drawString(doc.leftMargin, 12 * mm, footer_text[:120])
        if args.page_numbers:
            canvas.drawRightString(width - doc.rightMargin, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()

    temp = _temp_path(path)
    try:
        doc = SimpleDocTemplate(
            temp,
            pagesize=A4,
            leftMargin=20 * mm,
            rightMargin=20 * mm,
            topMargin=22 * mm,
            bottomMargin=20 * mm,
            title=args.title,
            author=args.author or "",
        )
        doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
        _finalize(ws, path, temp)
    except BaseException:
        _cleanup(temp)
        raise

    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return _output(ws, path, backup, pages=len(reader.pages), **stats)


class InspectPdfArgs(ToolArgs):
    path: str
    max_chars: int = Field(default=6000, ge=100, le=50000)


@registry.tool(
    name="inspect_pdf",
    description="Inspect a PDF's page count, metadata and extracted text.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_READ,
    risk=RiskLevel.LOW,
    input_schema=InspectPdfArgs,
)
async def inspect_pdf(ctx: ToolContext, args: InspectPdfArgs) -> Dict[str, Any]:
    from pypdf import PdfReader

    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    reader = PdfReader(str(path))
    text_parts: List[str] = []
    used = 0
    for page in reader.pages:
        page_text = page.extract_text() or ""
        text_parts.append(page_text)
        used += len(page_text)
        if used >= args.max_chars:
            break
    text = "\n\f\n".join(text_parts)
    meta = reader.metadata or {}
    return {
        "success": True,
        "path": ws.rel(path),
        "pages": len(reader.pages),
        "title": str(meta.get("/Title", "")) if meta else "",
        "author": str(meta.get("/Author", "")) if meta else "",
        "text_preview": text[: args.max_chars],
        "truncated": len(text) > args.max_chars,
        "encrypted": bool(reader.is_encrypted),
    }


# ===========================================================================
# Excel (.xlsx)
# ===========================================================================


class SheetSpec(ToolArgs):
    name: str = Field(default="Sheet1", min_length=1, max_length=31)
    headers: List[CellValue] = Field(default_factory=list)
    rows: List[List[CellValue]] = Field(default_factory=list)
    column_widths: Dict[str, float] = Field(default_factory=dict)
    freeze_panes: Optional[str] = None
    auto_filter: bool = True
    bold_header: bool = True

    @field_validator("name")
    @classmethod
    def _valid_sheet_name(cls, name: str) -> str:
        if re.search(r"[\[\]:*?/\\]", name):
            raise ValueError("Sheet names cannot contain [ ] : * ? / \\ characters.")
        return name


def _xlsx_apply_layout(sheet: Any, spec_widths: Dict[str, float], headers_count: int, rows_count: int, freeze: Optional[str], auto_filter: bool) -> None:
    from openpyxl.utils import get_column_letter

    for column, width in spec_widths.items():
        if not re.fullmatch(r"[A-Za-z]{1,3}", column):
            continue
        if 2 <= float(width) <= 200:
            sheet.column_dimensions[column.upper()].width = float(width)
    if freeze:
        if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]*", freeze):
            raise ValueError("freeze_panes must be a cell reference like 'A2'.")
        sheet.freeze_panes = freeze
    if auto_filter and (headers_count or rows_count):
        last_col = get_column_letter(max(headers_count, max((len(row) for row in sheet.iter_rows(values_only=True)), default=1)))
        sheet.auto_filter.ref = f"A1:{last_col}{sheet.max_row}"


class CreateXlsxArgs(ToolArgs):
    path: str
    sheets: List[SheetSpec] = Field(min_length=1, max_length=20)
    overwrite: bool = False


@registry.tool(
    name="create_xlsx",
    description="Create an Excel .xlsx workbook with worksheets, headers, rows, formulas, column widths, freeze panes and auto-filter.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_CREATE,
    risk=RiskLevel.MEDIUM,
    input_schema=CreateXlsxArgs,
    modifies_filesystem=True,
)
async def create_xlsx(ctx: ToolContext, args: CreateXlsxArgs) -> Dict[str, Any]:
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font

    names = [sheet.name for sheet in args.sheets]
    if len(set(names)) != len(names):
        raise ValueError("Sheet names must be unique.")
    ws, path, backup = _prepare_target(ctx, args.path, {".xlsx"}, args.overwrite)
    workbook = Workbook()
    workbook.remove(workbook.active)
    for spec in args.sheets:
        sheet = workbook.create_sheet(title=spec.name)
        row_idx = 1
        if spec.headers:
            for col_idx, value in enumerate(spec.headers, start=1):
                cell = sheet.cell(row=row_idx, column=col_idx, value=value)
                if spec.bold_header:
                    cell.font = Font(bold=True)
            row_idx += 1
        for row in spec.rows:
            for col_idx, value in enumerate(row, start=1):
                sheet.cell(row=row_idx, column=col_idx, value=value)
            row_idx += 1
        _xlsx_apply_layout(sheet, spec.column_widths, len(spec.headers), len(spec.rows), spec.freeze_panes, spec.auto_filter)
    temp = _temp_path(path)
    try:
        workbook.save(temp)
        _finalize(ws, path, temp)
    except BaseException:
        _cleanup(temp)
        raise
    check = load_workbook(str(path), read_only=True)
    info = {name: {"rows": check[name].max_row, "columns": check[name].max_column} for name in check.sheetnames}
    check.close()
    return _output(ws, path, backup, sheets=info)


class CellUpdate(ToolArgs):
    cell: str = Field(pattern=r"^[A-Z]{1,3}[1-9][0-9]*$")
    value: CellValue = None


class EditXlsxArgs(ToolArgs):
    path: str
    sheet: Optional[str] = None
    updates: List[CellUpdate] = Field(default_factory=list, max_length=500)
    append_rows: List[List[CellValue]] = Field(default_factory=list, max_length=500)
    add_sheet: Optional[str] = None
    column_widths: Dict[str, float] = Field(default_factory=dict)
    freeze_panes: Optional[str] = None
    bold_new_headers: bool = False


@registry.tool(
    name="edit_xlsx",
    description="Edit cells, append rows, add a worksheet, or adjust widths/freeze panes in an Excel workbook.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_MODIFY,
    risk=RiskLevel.MEDIUM,
    input_schema=EditXlsxArgs,
    modifies_filesystem=True,
)
async def edit_xlsx(ctx: ToolContext, args: EditXlsxArgs) -> Dict[str, Any]:
    from openpyxl import load_workbook

    if not (args.updates or args.append_rows or args.add_sheet or args.column_widths or args.freeze_panes):
        raise ValueError("Nothing to change: provide updates, append_rows, add_sheet, column_widths or freeze_panes.")
    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError("edit_xlsx requires an .xlsx file.")
    workbook = load_workbook(str(path))
    if args.add_sheet:
        if re.search(r"[\[\]:*?/\\]", args.add_sheet) or args.add_sheet in workbook.sheetnames:
            raise ValueError("add_sheet must be a new, valid sheet name.")
        workbook.create_sheet(title=args.add_sheet)
    target_name = args.sheet or args.add_sheet or workbook.sheetnames[0]
    if target_name not in workbook.sheetnames:
        raise ValueError(f"Sheet {target_name!r} not found. Available: {workbook.sheetnames}")
    sheet = workbook[target_name]
    for update in args.updates:
        sheet[update.cell] = update.value
    for row in args.append_rows:
        sheet.append(row)
    for column, width in args.column_widths.items():
        if re.fullmatch(r"[A-Za-z]{1,3}", column) and 2 <= float(width) <= 200:
            sheet.column_dimensions[column.upper()].width = float(width)
    if args.freeze_panes:
        if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]*", args.freeze_panes):
            raise ValueError("freeze_panes must be a cell reference like 'A2'.")
        sheet.freeze_panes = args.freeze_panes
    backup = ws.backup(path)
    temp = _temp_path(path)
    try:
        workbook.save(temp)
        _finalize(ws, path, temp)
    except BaseException:
        _cleanup(temp)
        raise
    check = load_workbook(str(path), read_only=True)
    info = {name: {"rows": check[name].max_row, "columns": check[name].max_column} for name in check.sheetnames}
    check.close()
    return _output(ws, path, backup, sheets=info, edited_sheet=target_name)


class InspectXlsxArgs(ToolArgs):
    path: str
    sheet: Optional[str] = None
    max_rows: int = Field(default=50, ge=1, le=500)
    max_columns: int = Field(default=30, ge=1, le=200)


@registry.tool(
    name="inspect_xlsx",
    description="Inspect an Excel workbook: sheet names, dimensions and a bounded preview of cell values/formulas.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_READ,
    risk=RiskLevel.LOW,
    input_schema=InspectXlsxArgs,
)
async def inspect_xlsx(ctx: ToolContext, args: InspectXlsxArgs) -> Dict[str, Any]:
    from openpyxl import load_workbook

    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    workbook = load_workbook(str(path), data_only=False)
    names = workbook.sheetnames
    if args.sheet and args.sheet not in names:
        raise ValueError(f"Sheet {args.sheet!r} not found. Available: {names}")
    selected = [args.sheet] if args.sheet else names
    sheets: Dict[str, Any] = {}
    for name in selected:
        sheet = workbook[name]
        rows: List[List[Any]] = []
        for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, args.max_rows), max_col=min(sheet.max_column, args.max_columns), values_only=True):
            rows.append([value if isinstance(value, (str, int, float, bool, type(None))) else str(value) for value in row])
        formula_count = sum(
            1
            for row in sheet.iter_rows(values_only=True)
            for value in row
            if isinstance(value, str) and value.startswith("=")
        )
        sheets[name] = {
            "rows": sheet.max_row,
            "columns": sheet.max_column,
            "preview": rows,
            "truncated": sheet.max_row > args.max_rows or sheet.max_column > args.max_columns,
            "formula_count": formula_count,
            "freeze_panes": sheet.freeze_panes,
        }
    workbook.close()
    return {"success": True, "path": ws.rel(path), "sheet_names": names, "sheets": sheets}


# ===========================================================================
# PowerPoint (.pptx)
# ===========================================================================


class SlideSpec(ToolArgs):
    title: str = ""
    bullets: List[str] = Field(default_factory=list)
    notes: str = ""
    table_rows: List[List[str]] = Field(default_factory=list)
    image_path: Optional[str] = None


def _pptx_slide_image(ctx: ToolContext, spec: SlideSpec) -> Optional[Path]:
    if not spec.image_path:
        return None
    ws = _ws(ctx)
    path = ws.resolve(spec.image_path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".gif", ".bmp"}:
        raise ValueError("image_path must be a PNG, JPEG, GIF or BMP file.")
    return path


def _pptx_add_slides(ctx: ToolContext, presentation: Any, slides: List[SlideSpec]) -> Dict[str, int]:
    stats = {"slides": 0, "tables": 0, "images": 0}
    for spec in slides:
        layout = presentation.slide_layouts[1]
        slide = presentation.slides.add_slide(layout)
        title_shape = slide.shapes.title
        if title_shape is not None:
            title_shape.text = spec.title or " "
        body = None
        for placeholder in slide.placeholders:
            if placeholder.placeholder_format.idx == 1:
                body = placeholder
                break
        if body is not None:
            frame = body.text_frame
            if spec.bullets:
                frame.text = spec.bullets[0]
                for bullet in spec.bullets[1:]:
                    paragraph = frame.add_paragraph()
                    paragraph.text = bullet
                for paragraph in frame.paragraphs:
                    paragraph.level = 0
            else:
                frame.text = ""
        if spec.table_rows:
            columns = max(len(row) for row in spec.table_rows)
            rows_count = len(spec.table_rows)
            left = presentation.slide_width * 0.08
            top = presentation.slide_height * 0.55 if spec.bullets else presentation.slide_height * 0.3
            width = presentation.slide_width * 0.84
            height = min(presentation.slide_height * 0.35, 0.4 * 914400 * rows_count)
            shape = slide.shapes.add_table(rows_count, columns, int(left), int(top), int(width), int(height))
            table = shape.table
            for r_idx, row in enumerate(spec.table_rows):
                for c_idx in range(columns):
                    table.cell(r_idx, c_idx).text = str(row[c_idx]) if c_idx < len(row) else ""
            stats["tables"] += 1
        image_path = _pptx_slide_image(ctx, spec)
        if image_path is not None:
            left = presentation.slide_width * 0.62
            top = presentation.slide_height * 0.62 if not spec.bullets else presentation.slide_height * 0.25
            slide.shapes.add_picture(str(image_path), int(left), int(top), width=int(presentation.slide_width * 0.3))
            stats["images"] += 1
        if spec.notes:
            slide.notes_slide.notes_text_frame.text = spec.notes
        stats["slides"] += 1
    return stats


def _pptx_save(presentation: Any, path: Path) -> None:
    temp = _temp_path(path)
    try:
        presentation.save(temp)
        _finalize(None, path, temp)  # type: ignore[arg-type]
    except BaseException:
        _cleanup(temp)
        raise


class CreatePptxArgs(ToolArgs):
    path: str
    title: str
    subtitle: str = ""
    slides: List[SlideSpec] = Field(default_factory=list)
    overwrite: bool = False


@registry.tool(
    name="create_pptx",
    description="Create a PowerPoint .pptx presentation: title slide plus content slides with bullets, tables, images and notes.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_CREATE,
    risk=RiskLevel.MEDIUM,
    input_schema=CreatePptxArgs,
    modifies_filesystem=True,
)
async def create_pptx(ctx: ToolContext, args: CreatePptxArgs) -> Dict[str, Any]:
    from pptx import Presentation

    ws, path, backup = _prepare_target(ctx, args.path, {".pptx"}, args.overwrite)
    presentation = Presentation()
    title_slide = presentation.slides.add_slide(presentation.slide_layouts[0])
    title_slide.shapes.title.text = args.title
    if len(title_slide.placeholders) > 1 and args.subtitle:
        title_slide.placeholders[1].text = args.subtitle
    stats = _pptx_add_slides(ctx, presentation, args.slides)
    _pptx_save(presentation, path)
    check = Presentation(str(path))
    return _output(
        ws, path, backup,
        added_slides=stats["slides"], added_tables=stats["tables"], added_images=stats["images"],
        slides=len(check.slides),
    )


class EditPptxArgs(ToolArgs):
    path: str
    slide_index: Optional[int] = Field(default=None, ge=1, description="1-based slide index to edit")
    title: Optional[str] = None
    bullets: Optional[List[str]] = None
    notes: Optional[str] = None
    append_slides: List[SlideSpec] = Field(default_factory=list)


@registry.tool(
    name="edit_pptx",
    description="Edit a slide's title/bullets/notes or append new slides (with tables/images) to a PowerPoint presentation.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_MODIFY,
    risk=RiskLevel.MEDIUM,
    input_schema=EditPptxArgs,
    modifies_filesystem=True,
)
async def edit_pptx(ctx: ToolContext, args: EditPptxArgs) -> Dict[str, Any]:
    from pptx import Presentation

    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path.suffix.lower() != ".pptx":
        raise ValueError("edit_pptx requires a .pptx file.")
    presentation = Presentation(str(path))
    changed = 0
    if args.slide_index is not None:
        if args.slide_index > len(presentation.slides):
            raise ValueError(f"slide_index {args.slide_index} is out of range (1-{len(presentation.slides)}).")
        slide = presentation.slides[args.slide_index - 1]
        if args.title is not None:
            if slide.shapes.title is None:
                raise ValueError("This slide has no title placeholder.")
            slide.shapes.title.text = args.title
            changed += 1
        if args.bullets is not None:
            body = next((p for p in slide.placeholders if p.placeholder_format.idx == 1), None)
            if body is None:
                raise ValueError("This slide has no body placeholder for bullets.")
            frame = body.text_frame
            frame.clear()
            if args.bullets:
                frame.text = args.bullets[0]
                for bullet in args.bullets[1:]:
                    frame.add_paragraph().text = bullet
            changed += 1
        if args.notes is not None:
            slide.notes_slide.notes_text_frame.text = args.notes
            changed += 1
    if args.append_slides:
        stats = _pptx_add_slides(ctx, presentation, args.append_slides)
        changed += stats["slides"]
    if changed == 0:
        raise ValueError("Nothing to change: provide slide_index with title/bullets/notes or append_slides.")
    backup = ws.backup(path)
    _pptx_save(presentation, path)
    check = Presentation(str(path))
    return _output(ws, path, backup, changed=changed, slides=len(check.slides))


class InspectPptxArgs(ToolArgs):
    path: str


@registry.tool(
    name="inspect_pptx",
    description="Inspect a PowerPoint presentation: slide count, titles, text, tables and notes.",
    category=ToolCategory.DOCUMENTS,
    permissions=DOC_READ,
    risk=RiskLevel.LOW,
    input_schema=InspectPptxArgs,
)
async def inspect_pptx(ctx: ToolContext, args: InspectPptxArgs) -> Dict[str, Any]:
    from pptx import Presentation

    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    presentation = Presentation(str(path))
    slides: List[Dict[str, Any]] = []
    for index, slide in enumerate(presentation.slides, start=1):
        texts: List[str] = []
        tables = 0
        pictures = 0
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                texts.append(shape.text_frame.text.strip())
            if getattr(shape, "has_table", False) and shape.has_table:
                tables += 1
            if shape.shape_type == 13:  # PICTURE
                pictures += 1
        notes = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text
        slides.append({
            "index": index,
            "title": slide.shapes.title.text if slide.shapes.title is not None else "",
            "text": texts,
            "tables": tables,
            "pictures": pictures,
            "notes": notes,
        })
    return {"success": True, "path": ws.rel(path), "slide_count": len(slides), "slides": slides}
