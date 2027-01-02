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

DOCLING = {".pdf", ".docx", ".pptx", ".xlsx", ".csv", ".html", ".htm",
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


def resolve_safe(url: httpx.URL) -> str:
    """Validate the URL and return one public IP for it."""
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError("Invalid URL")
    if url.port not in (None, 80, 443):
        raise ValueError("Port not allowed")
    if url.userinfo:
        raise ValueError("Credentials in URL not allowed")

    host = url.raw_host.decode("ascii")
    addresses = [info[4][0] for info in socket.getaddrinfo(host, None)]
    for address in addresses:
        ip = ipaddress.ip_address(address)
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise ValueError("Internal address blocked")
    return addresses[0]

def download(url: str) -> tuple[bytes, str]:
    limit = settings.max_file_mb * 1024 * 1024
    deadline = time.monotonic() + 60

    for _ in range(5):                                  
        target = httpx.URL(url)
        ip = resolve_safe(target)

        with httpx.Client(timeout=20, trust_env=False) as client:   
            request = client.build_request(
                "GET",
                target.copy_with(host=ip),              
                headers={"Host": target.netloc.decode("ascii")},
                extensions={"sni_hostname": target.raw_host.decode("ascii")},
            )
            response = client.send(request, stream=True)
            try:
                if response.is_redirect:
                    url = urljoin(url, response.headers["location"])
                    continue
                response.raise_for_status()

                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > limit:
                        raise ValueError("Download too large")
                    if time.monotonic() > deadline:
                        raise ValueError("Download too slow")
                return bytes(body), response.headers.get("content-type", "")
            finally:
                response.close()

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

    jobs = []                                   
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




