from uuid import uuid4

import pytest
from docx import Document
from openpyxl import Workbook
from pypdf import PdfWriter

from backend.app.workspace_artifacts import WorkspaceArtifactStore
from backend.app.document_files import (
    MAX_DOCUMENT_BYTES,
    MAX_OUTPUT_CHARS,
    WorkspaceDocumentService,
    register_workspace_document_tool,
)
from backend.app.tool_gateway import ToolGateway
from backend.app.workspace_files import WorkspaceFileService


def owner():
    return {"workspace_id": str(uuid4())}


def test_extract_docx_paragraphs_and_tables(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    root = files._root_for(files._workspace_id(context))
    document = Document()
    document.add_paragraph("TIGER AI document")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Status"
    document.save(root / "brief.docx")

    result = WorkspaceDocumentService(files).read_document(context, "brief.docx")
    assert result["format"] == "docx"
    assert "TIGER AI document" in result["text"]
    assert "Name | Status" in result["text"]
    assert result["content_is_untrusted"] is True
    assert result["execution"] == "read_only_no_macros_no_embedded_code"


def test_extract_xlsx_values_without_recalculating_formulas(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    root = files._root_for(files._workspace_id(context))
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Budget"
    sheet.append(["Item", "Cost"])
    sheet.append(["Hosting", 0])
    workbook.save(root / "budget.xlsx")

    result = WorkspaceDocumentService(files).read_document(context, "budget.xlsx")
    assert result["format"] == "xlsx"
    assert "[Sheet: Budget]" in result["text"]
    assert "Hosting\t0" in result["text"]
    assert result["cells_read"] >= 4


def test_extract_pdf_pages(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    root = files._root_for(files._workspace_id(context))
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with (root / "blank.pdf").open("wb") as handle:
        writer.write(handle)

    result = WorkspaceDocumentService(files).read_document(context, "blank.pdf")
    assert result["format"] == "pdf"
    assert result["total_pages"] == 1
    assert result["pages_read"] == 1


def test_document_reader_rejects_unsupported_oversized_and_missing_files(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    root = files._root_for(files._workspace_id(context))
    (root / "script.py").write_text("print('no')", encoding="utf-8")
    with pytest.raises(ValueError, match="Supported document formats"):
        WorkspaceDocumentService(files).read_document(context, "script.py")
    (root / "large.pdf").write_bytes(b"x" * (MAX_DOCUMENT_BYTES + 1))
    with pytest.raises(ValueError, match="limited"):
        WorkspaceDocumentService(files).read_document(context, "large.pdf")
    with pytest.raises(FileNotFoundError):
        WorkspaceDocumentService(files).read_document(context, "missing.docx")


def test_document_reader_enforces_workspace_and_secret_path_boundaries(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    with pytest.raises(PermissionError):
        WorkspaceDocumentService(files).read_document(context, "../outside.pdf")
    with pytest.raises(PermissionError):
        WorkspaceDocumentService(files).read_document(context, ".env")


@pytest.mark.asyncio
async def test_document_tool_is_read_only_typed_and_requires_trusted_context(tmp_path):
    gateway = ToolGateway()
    files = WorkspaceFileService(tmp_path)
    register_workspace_document_tool(gateway, files)
    spec = {item.name: item for item in gateway.describe()}["workspace.document.read"]
    assert spec.risk.value == "read_only"
    assert spec.requires_approval is False
    with pytest.raises(Exception, match="trusted task context"):
        await gateway.invoke("workspace.document.read", {"path": "report.docx"})
    with pytest.raises(Exception):
        await gateway.invoke(
            "workspace.document.read",
            {"path": "report.docx", "execute_macros": True},
            context=owner(),
        )


def test_document_output_limit_is_bounded():
    assert MAX_OUTPUT_CHARS == 40_000

def test_office_parser_rejects_invalid_and_expansion_heavy_archives(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    root = files._root_for(files._workspace_id(context))
    (root / "invalid.docx").write_bytes(b"not a zip archive")
    with pytest.raises(ValueError, match="archive is invalid"):
        WorkspaceDocumentService(files).read_document(context, "invalid.docx")

    import zipfile

    with zipfile.ZipFile(root / "expanded.xlsx", "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", "A" * (50 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match="expands beyond"):
        WorkspaceDocumentService(files).read_document(context, "expanded.xlsx")


def test_uploaded_docx_artifact_can_be_extracted_through_typed_tool(tmp_path):
    from uuid import UUID

    files = WorkspaceFileService(tmp_path / "workspace")
    artifacts = WorkspaceArtifactStore(files)
    context = owner()
    document = Document()
    document.add_paragraph("Uploaded TIGER AI brief")
    source = tmp_path / "uploaded.docx"
    document.save(source)
    saved = artifacts.save(context, "brief.docx", source.read_bytes())

    service = WorkspaceDocumentService(files)
    result = service.read_artifact(context, UUID(saved["artifact_id"]), artifacts)
    assert result["artifact_id"] == saved["artifact_id"]
    assert result["path"] == "brief.docx"
    assert "Uploaded TIGER AI brief" in result["text"]
    assert result["content_is_untrusted"] is True

    gateway = ToolGateway()
    register_workspace_document_tool(gateway, files, artifacts)
    tool_result = await_extract(gateway, context, saved["artifact_id"])
    assert tool_result["artifact_id"] == saved["artifact_id"]


def await_extract(gateway, context, artifact_id):
    import asyncio

    return asyncio.run(gateway.invoke(
        "workspace.artifact.extract",
        {"artifact_id": artifact_id},
        context={"task_id": str(uuid.uuid4()), **context},
    ))
