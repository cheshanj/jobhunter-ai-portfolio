"""Tests for external resume corpus preparation."""
import json
import zipfile

from notebooks.prepare_external_resume_corpus import prepare, redact


def test_redact_removes_direct_contact_identifiers():
    text = "Jane Doe jane@example.com +1 (604) 555-1234 https://example.com portfolio"

    cleaned = redact(text)

    assert "jane@example.com" not in cleaned
    assert "604" not in cleaned
    assert "https://example.com" not in cleaned
    assert "[EMAIL]" in cleaned
    assert "[PHONE]" in cleaned
    assert "[URL]" in cleaned


def test_prepare_writes_redacted_resume_corpus(tmp_path):
    input_dir = tmp_path / "external"
    input_dir.mkdir()
    words = " ".join(["operations"] * 90)
    (input_dir / "resumes.csv").write_text(
        "Category,Text\n"
        f"Admin,Jane jane@example.com +1 604 555 9999 {words}\n",
        encoding="utf-8",
    )
    output = tmp_path / "corpus.jsonl"

    count = prepare(input_dir, output, min_words=20)

    assert count == 1
    row = json.loads(output.read_text(encoding="utf-8"))
    assert row["source"] == "resumes.csv"
    assert row["category"] == "Admin"
    assert "jane@example.com" not in row["text"]
    assert "[EMAIL]" in row["text"]


def test_prepare_includes_pdf_resumes(tmp_path):
    import typst

    input_dir = tmp_path / "external" / "pdfs" / "Healthcare"
    input_dir.mkdir(parents=True)
    words = " ".join(["patient scheduling"] * 40)
    pdf_path = input_dir / "resume.pdf"
    pdf_path.write_bytes(typst.compile(
        b"#text(sys.inputs.body)",
        sys_inputs={"body": f"Jane jane@example.com +1 604 555 9999 {words}"},
    ))
    output = tmp_path / "corpus.jsonl"

    count = prepare(input_dir.parent.parent, output, min_words=20)

    assert count == 1
    row = json.loads(output.read_text(encoding="utf-8"))
    assert row["source"] == "pdfs/Healthcare/resume.pdf"
    assert row["category"] == "Healthcare"
    assert "jane@example.com" not in row["text"]
    assert "[EMAIL]" in row["text"]


def test_prepare_includes_pdf_resumes_inside_zip(tmp_path):
    import typst

    input_dir = tmp_path / "external"
    input_dir.mkdir()
    pdf_path = tmp_path / "resume.pdf"
    words = " ".join(["inventory coordination"] * 40)
    pdf_path.write_bytes(typst.compile(
        b"#text(sys.inputs.body)",
        sys_inputs={"body": f"Jane jane@example.com +1 604 555 9999 {words}"},
    ))
    with zipfile.ZipFile(input_dir / "archive.zip", "w") as archive:
        archive.write(pdf_path, "resumes/Admin/resume.pdf")
    output = tmp_path / "corpus.jsonl"

    count = prepare(input_dir, output, min_words=20)

    assert count == 1
    row = json.loads(output.read_text(encoding="utf-8"))
    assert row["source"] == "archive.zip/resumes/Admin/resume.pdf"
    assert row["category"] == "Admin"
    assert "jane@example.com" not in row["text"]
    assert "[EMAIL]" in row["text"]
