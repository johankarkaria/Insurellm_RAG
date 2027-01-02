"""Stages 4-9: OCR checks, duplicates, language, PII and the quality gate."""

import hashlib
import re
from functools import lru_cache

from datasketch import MinHash, MinHashLSH
from langdetect import DetectorFactory, LangDetectException, detect

DetectorFactory.seed = 0                      

ALLOWED_LANGUAGES = {"en"}
MIN_CHARS = 50
NEAR_DUPLICATE = 0.9
# Names are NOT masked: the assistant must answer questions about people.
PII_ENTITIES = ["US_SSN", "CREDIT_CARD", "US_BANK_NUMBER", "IBAN_CODE"]

# letters that OCR confuses with digits, inside money values or dates
SUSPICIOUS = [
    re.compile(r"[$€£₹]\s?(?=[\dOolI,.]*[OolI])(?=[OolI,.]*\d)[\dOolI,.]+"),
    re.compile(r"\b(?=[\dOolI/-]*[OolI])\d[\dOolI]?[/-][\dOolI]{1,2}[/-][\dOolI]{2,4}\b"),
]
VALUES = re.compile(r"\d+(?:[.,/-]\d+)*")

INJECTION = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+)?(previous|prior|above)\s+(instructions|prompts)"
    r"|reveal\s+(your\s+|the\s+)?system\s+prompt",
    re.IGNORECASE,
)
def ocr_issues(text: str) -> list[str]:
    return [m.group() for pattern in SUSPICIOUS for m in pattern.finditer(text)]


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Deduplicator:
    def __init__(self) -> None:
        self.hashes: dict[str, str] = {}
        self.index = MinHashLSH(threshold=NEAR_DUPLICATE, num_perm=128)
        self.values: dict[str, tuple] = {}

    def check(self, source: str, text: str) -> tuple[str, str] | None:
        digest = content_hash(text)
        if digest in self.hashes:
            return "reject", f"Exact duplicate of {self.hashes[digest]}"
        self.hashes[digest] = source

        words = text.lower().split()
        signature = MinHash(num_perm=128)
        for i in range(max(1, len(words) - 4)):
            signature.update(" ".join(words[i : i + 5]).encode("utf-8"))

        values = tuple(sorted(VALUES.findall(text)))
        matches = self.index.query(signature)
        self.index.insert(source, signature)
        self.values[source] = values
        for other in matches:
            # same wording but different numbers or dates is a separate record
            if self.values[other] == values:
                return "review", f"Near duplicate of {other}"
        return None


def language_of(text: str) -> str:
    try:
        return detect(text[:5000])
    except LangDetectException:
        return "unknown"


@lru_cache(maxsize=1)
def _presidio():
    from presidio_analyzer import AnalyzerEngine
    from presidio_analyzer.nlp_engine import NlpEngineProvider
    from presidio_anonymizer import AnonymizerEngine

    nlp = NlpEngineProvider(nlp_configuration={
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
    }).create_engine()
    return AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"]), AnonymizerEngine()


def mask_pii(text: str) -> tuple[str, int]:
    """Replace sensitive values with their type, such as <US_SSN>."""
    analyzer, anonymizer = _presidio()
    found = analyzer.analyze(text=text, language="en", entities=PII_ENTITIES,
                             score_threshold=0.4)
    if not found:
        return text, 0
    return anonymizer.anonymize(text=text, analyzer_results=found).text, len(found)


def assess(document: dict, dedup: Deduplicator) -> tuple[str, dict, list[str]]:
    """Quality gate: return (pass | review | reject, document, reasons)."""
    text = document["text"]
    if len(text) < MIN_CHARS:
        return "reject", document, ["Too short"]
    if text.count("\ufffd") / len(text) > 0.05:
        return "reject", document, ["Garbled text"]

    duplicate = dedup.check(document["source"], text)
    if duplicate and duplicate[0] == "reject":
        return "reject", document, [duplicate[1]]

    reasons = [duplicate[1]] if duplicate else []
    if "\ufffd" in text:
        reasons.append("Unreadable characters")
    if INJECTION.search(text):
        reasons.append("Possible prompt injection")
    if issues := ocr_issues(text):
        reasons.append(f"{len(issues)} suspicious OCR value(s)")
    language = language_of(text)
    if language not in ALLOWED_LANGUAGES:
        reasons.append(f"Unexpected language: {language}")

    masked, count = mask_pii(text)
    document = {**document, "text": masked, "language": language,
                "pii_masked": count, "hash": content_hash(masked)}
    return ("review" if reasons else "pass"), document, reasons