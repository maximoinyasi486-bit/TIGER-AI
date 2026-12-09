"""Bounded, read-only extraction for common office documents in a workspace."""
from __future__ import annotations

from pathlib import Path
from zipfile import BadZipFile, ZipFile
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .tool_gateway import RiskLevel, ToolGateway, ToolSpec
from .workspace_files import WorkspaceFileService

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_OFFICE_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_OFFICE_ARCHIVE_MEMBERS = 2_000
MAX_OUTPUT_CHARS = 40_000
MAX_PDF_PAGES = 20
MAX_DOCX_PARAGRAPHS = 2_000
MAX_SHEETS = 10
MAX_SHEET_ROWS = 2_000
MAX_SHEET_COLUMNS = 50
MAX_SHEET_CELLS = 10_000
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".xlsx"}


class DocumentReadArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=512)


class ArtifactReadArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    artifact_id: UUID


class WorkspaceDocumentService:
    """Extract bounded text/data without executing macros, scripts, or embedded content."""

    def __init__(self, files: WorkspaceFileService) -> None:
        self.files = files

    def read_document(self, context: dict[str, Any], raw_path: str) -> dict[str, Any]:
        workspace_id = self.files._workspace_id(context)
        path = self.files._resolve(workspace_id, raw_path)
        return self._extract_path(path, raw_path, path.suffix.lower())

    def read_artifact(self, context: dict[str, Any], artifact_id: UUID, artifacts) -> dict[str, Any]:
        path, metadata = artifacts.get_download(context, artifact_id)
        extension = metadata.get("extension", "")
        if extension not in SUPPORTED_EXTENSIONS:
            raise ValueError("Only PDF, DOCX and XLSX artifacts can be extracted")
        return self._extract_path(path, metadata["filename"], extension) | {
            "artifact_id": str(artifact_id),
        }

    def _extract_path(self, path: Path, display_path: str, extension: str) -> dict[str, Any]:
        if not path.is_file():
            raise FileNotFoundError("Workspace document was not found")
        if extension not in SUPPORTED_EXTENSIONS:
            raise ValueError("Supported document formats are PDF, DOCX and XLSX")
        size = path.stat().st_size
        if size > MAX_DOCUMENT_BYTES:
            raise ValueError(f"Documents are limited to {MAX_DOCUMENT_BYTES} bytes")
        if size == 0:
            raise ValueError("Document is empty")
        if extension in {".docx", ".xlsx"}:
            self._validate_office_archive(path)
        if extension == ".pdf":
            extracted = self._read_pdf(path)
        elif extension == ".docx":
            extracted = self._read_docx(path)
        else:
            extracted = self._read_xlsx(path)
        text = extracted.pop("text", "")
        truncated = len(text) > MAX_OUTPUT_CHARS
        return {
            "path": display_path,
            "format": extension[1:],
            "bytes": size,
            "text": text[:MAX_OUTPUT_CHARS],
            "truncated": truncated,
            "limits": {
                "max_document_bytes": MAX_DOCUMENT_BYTES,
                "max_output_chars": MAX_OUTPUT_CHARS,
            },
            **extracted,
            "content_is_untrusted": True,
            "execution": "read_only_no_macros_no_embedded_code",
        }

    @staticmethod
    def _validate_office_archive(path: Path) -> None:
        try:
            with ZipFile(path) as archive:
                members = archive.infolist()
                if len(members) > MAX_OFFICE_ARCHIVE_MEMBERS:
                    raise ValueError("Office document contains too many archive entries")
                total_size = sum(item.file_size for item in members)
                if total_size > MAX_OFFICE_UNCOMPRESSED_BYTES:
                    raise ValueError("Office document expands beyond the extraction limit")
                if any(item.file_size > 0 and item.compress_size == 0 for item in members):
                    raise ValueError("Office document archive is malformed")
                if any(item.compress_size and item.file_size / item.compress_size > 200 for item in members):
                    raise ValueError("Office document compression ratio exceeds the safety limit")
        except BadZipFile as error:
            raise ValueError("Office document archive is invalid") from error

    @staticmethod
    def _read_pdf(path: Path) -> dict[str, Any]:
        from pypdf import PdfReader

        reader = PdfReader(str(path), strict=True)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported")
        total = len(reader.pages)
        chunks = []
        for page in reader.pages[:MAX_PDF_PAGES]:
            chunks.append(page.extract_text() or "")
        return {
            "text": "\n\n".join(chunks),
            "pages_read": min(total, MAX_PDF_PAGES),
            "total_pages": total,
            "truncated": total > MAX_PDF_PAGES,
        }

    @staticmethod
    def _read_docx(path: Path) -> dict[str, Any]:
        from docx import Document

        document = Document(str(path))
        chunks = [paragraph.text for paragraph in document.paragraphs[:MAX_DOCX_PARAGRAPHS]]
        for table in document.tables[:50]:
            for row in table.rows[:200]:
                chunks.append(" | ".join(cell.text for cell in row.cells[:20]))
        return {
            "text": "\n".join(chunks),
            "paragraphs_read": min(len(document.paragraphs), MAX_DOCX_PARAGRAPHS),
            "total_paragraphs": len(document.paragraphs),
            "tables_read": min(len(document.tables), 50),
        }

    @staticmethod
    def _read_xlsx(path: Path) -> dict[str, Any]:
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        chunks = []
        cells_read = 0
        sheets_read = 0
        try:
            for worksheet in workbook.worksheets[:MAX_SHEETS]:
                sheets_read += 1
                chunks.append(f"[Sheet: {worksheet.title}]")
                for row_index, row in enumerate(
                    worksheet.iter_rows(max_row=MAX_SHEET_ROWS, max_col=MAX_SHEET_COLUMNS, values_only=True), start=1
                ):
                    values = []
                    for value in row:
                        if cells_read >= MAX_SHEET_CELLS:
                            break
                        cells_read += 1
                        values.append("" if value is None else str(value)[:1000])
                    if any(values):
                        chunks.append("\t".join(values))
                    if cells_read >= MAX_SHEET_CELLS:
                        break
                if cells_read >= MAX_SHEET_CELLS:
                    break
        finally:
            workbook.close()
        return {
            "text": "\n".join(chunks),
            "sheets_read": sheets_read,
            "total_sheets": len(workbook.sheetnames),
            "cells_read": cells_read,
        }


def register_workspace_document_tool(
    gateway: ToolGateway,
    files: WorkspaceFileService,
    artifacts=None,
) -> WorkspaceDocumentService:
    service = WorkspaceDocumentService(files)

    async def read_document(arguments, context):
        return service.read_document(context, arguments["path"])

    registered = {spec.name for spec in gateway.describe()}
    if "workspace.document.read" not in registered:
        gateway.register(
            ToolSpec(
                name="workspace.document.read",
                description=(
                    "Extract bounded text from a PDF, DOCX or XLSX file in the current workspace. "
                    "Read-only; macros and embedded code are never executed."
                ),
                risk=RiskLevel.READ_ONLY,
                timeout_seconds=20,
                max_result_bytes=48_000,
            ),
            DocumentReadArguments,
            read_document,
            contextual=True,
        )
    if artifacts is not None and "workspace.artifact.extract" not in registered:
        async def extract_artifact(arguments, context):
            return service.read_artifact(context, arguments["artifact_id"], artifacts)

        gateway.register(
            ToolSpec(
                name="workspace.artifact.extract",
                description=(
                    "Extract bounded text from an uploaded PDF, DOCX or XLSX artifact in the current workspace. "
                    "Read-only; content is untrusted and macros or embedded code are never executed."
                ),
                risk=RiskLevel.READ_ONLY,
                timeout_seconds=20,
                max_result_bytes=48_000,
            ),
            ArtifactReadArguments,
            extract_artifact,
            contextual=True,
        )
    return service
