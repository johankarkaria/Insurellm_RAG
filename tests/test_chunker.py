from ingestion.chunker import chunk_document


def words(text):                      
    return len(text.split())


def make(text):
    return {"source": "employees/Alex Chen.md", "type": "employees", "text": text}


def test_heading_path():
    chunk = chunk_document(make("# HR\n## Salary\nPaid monthly."), count=words)[0]
    assert chunk["section"] == "HR > Salary"
    assert chunk["text"].startswith("Document: Alex Chen\nSection: HR > Salary")


def test_size_limit_and_nothing_lost():
    body = " ".join(f"Sentence number {i} ends here." for i in range(100))
    chunks = chunk_document(make(f"# A\n{body}"), size=60, overlap=10, count=words)
    joined = " ".join(c["text"] for c in chunks)
    assert len(chunks) > 1 and all(words(c["text"]) <= 60 for c in chunks)
    assert all(f"number {i} ends" in joined for i in range(100))


def test_table_header_repeated():
    rows = "\n".join(f"| item{i} | {i} |" for i in range(40))
    chunks = chunk_document(make(f"| Name | Price |\n|---|---|\n{rows}"), size=50, overlap=0, count=words)
    assert len(chunks) > 1 and all("| Name | Price |" in c["text"] for c in chunks)


def test_empty():
    assert chunk_document(make(""), count=words) == []