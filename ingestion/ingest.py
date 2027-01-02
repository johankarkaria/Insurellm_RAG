"""Ingestion: load -> clean -> quality gate (chunking comes next)."""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from ingestion.cleaner import clean_text, find_boilerplate, remove_boilerplate
from ingestion.loader import load_documents
from ingestion.quality import Deduplicator, assess

logger = logging.getLogger(__name__)
REPORTS = Path(__file__).resolve().parent.parent / "reports"   # keep out of Git


def write_jsonl(path: Path, rows: list[dict]) -> None:
    lines = [json.dumps(row, ensure_ascii=False) for row in rows]
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")


def prepare_documents() -> list[dict]:
    documents, failures = load_documents()
    documents = [{**d, "text": clean_text(d["text"])} for d in documents]
    boilerplate = find_boilerplate(documents)

    dedup = Deduplicator()
    passed, audit = [], []
    for document in documents:
        lines = boilerplate.get(document["type"], set())
        document = {**document, "text": remove_boilerplate(document["text"], lines)}
        try:
            status, document, reasons = assess(document, dedup)
        except Exception as error:
            logger.exception("Check failed: %s", document["source"])
            status, reasons = "review", [f"Check failed: {error}"]
        audit.append({"source": document["source"], "status": status, "reasons": reasons})
        if status == "pass":
            passed.append(document)

    audit += [{"source": f["source"], "status": "reject", "reasons": [f["error"]]}
              for f in failures]

    REPORTS.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat()
    write_jsonl(REPORTS / "audit.jsonl", [{**row, "time": stamp} for row in audit])
    write_jsonl(REPORTS / "review.jsonl", [r for r in audit if r["status"] == "review"])
    write_jsonl(REPORTS / "quarantine.jsonl", [r for r in audit if r["status"] == "reject"])
    write_jsonl(REPORTS / "boilerplate.jsonl",
                [{"type": k, "lines": sorted(v)} for k, v in boilerplate.items() if v])
    return passed


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    passed = prepare_documents()
    print(f"Passed {len(passed)}. See reports/ for review and quarantine.")