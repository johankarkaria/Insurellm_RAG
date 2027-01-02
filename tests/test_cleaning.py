from ingestion.cleaner import clean_text, find_boilerplate, remove_boilerplate
from ingestion.quality import Deduplicator, assess, mask_pii, ocr_issues

TEXT = "Insurellm offers car insurance to customers. The annual premium is $1,200 for each policy."


def doc(source, text=TEXT):
    return {"source": source, "type": "general", "text": text}


def test_clean_text():
    assert clean_text("\ufeffa  \r\n\n\n\nb\u200b") == "a\n\nb"
    assert clean_text("| A |\n    code") == "| A |\n    code"


def test_boilerplate():
    docs = [doc(str(i), f"ACME Confidential\nBody number {i}") for i in range(5)]
    lines = find_boilerplate(docs)["general"]
    assert remove_boilerplate(docs[0]["text"], lines) == "Body number 0"


def test_ocr_issues():
    assert ocr_issues("Total $1,2O0 due 0l/02/2026")
    assert not ocr_issues("Total $1,200 due 01/02/2026")


def test_duplicates():
    dedup = Deduplicator()
    assert assess(doc("a"), dedup)[0] == "pass"
    assert assess(doc("b"), dedup)[0] == "reject"


def test_pii_keeps_names():
    text, count = mask_pii("Alex Chen paid with card 4111 1111 1111 1111.")
    assert count == 1 and "Alex Chen" in text and "4111" not in text