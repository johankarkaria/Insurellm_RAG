import ipaddress
import logging
import socket
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura
from docling.datamodel.base_models import ConversionStatus, InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption

from app.config import settings

logger = logging.getLogger(__name__)

DOCLING = {".pdf", ".docx", ".pptx", ".xlsx", ".csv", ".md", ".html", ".htm",
           ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}

options = PdfPipelineOptions(do_ocr=True, do_table_structure=True)
options.ocr_options.force_full_page_ocr = settings.force_ocr
converter = DocumentConverter(
    format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
)


def parse(path: Path) -> str:
    if path.stat().st_size > settings.max_file_mb * 1024 * 1024:
        raise ValueError("File too large")
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md"):
        text = path.read_text(encoding="utf-8", errors="replace")
    elif suffix in DOCLING:
        result = converter.convert(path)
        if result.status != ConversionStatus.SUCCESS:
            raise ValueError(f"Incomplete conversion: {result.status}")
        text = result.document.export_to_markdown()
    else:
        raise ValueError(f"Unsupported format: {suffix}")
    if not text.strip():
        raise ValueError("No text extracted")
    return text.strip()


def check_url(url: str) -> None:
    """Block non-web and internal addresses."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Invalid URL")
    for info in socket.getaddrinfo(parts.hostname, None):
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError("Internal address blocked")


def download(url: str) -> tuple[bytes, str]:
    for _ in range(5):                          # check every redirect
        check_url(url)
        with httpx.stream("GET", url, timeout=20) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["location"])
                continue
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > settings.max_file_mb * 1024 * 1024:
                    raise ValueError("Download too large")
            return bytes(body), response.headers.get("content-type", "")
    raise ValueError("Too many redirects")


def parse_url(url: str) -> str:
    body, content_type = download(url)
    if "application/pdf" in content_type:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "page.pdf"
            path.write_bytes(body)
            return parse(path)
    text = trafilatura.extract(body, include_tables=True)
    if not text:
        raise ValueError("No text extracted")
    return text


def load_documents() -> tuple[list[dict], list[dict]]:
    root = settings.knowledge_base_path
    if not root.is_dir():
        raise FileNotFoundError(f"Knowledge base not found: {root}")

    jobs = []                                   # (source, type, function, input)
    for file in sorted(root.rglob("*")):
        if file.is_file() and not file.name.startswith("."):
            relative = file.relative_to(root)
            kind = relative.parts[0] if len(relative.parts) > 1 else "general"
            jobs.append((relative.as_posix(), kind, parse, file))
    jobs += [(url, "web", parse_url, url) for url in settings.web_urls]

    documents, failures = [], []
    for source, kind, function, item in jobs:
        try:
            documents.append({"source": source, "type": kind, "text": function(item)})
        except Exception as error:
            logger.exception("Failed: %s", source)
            failures.append({"source": source, "error": str(error)})
    return documents, failures


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    docs, failed = load_documents()
    print(f"Loaded {len(docs)}, failed {len(failed)}")
    for item in failed:
        print(f"  {item['source']}: {item['error']}")