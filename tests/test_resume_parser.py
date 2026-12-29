from resume.parser import parse_resume


def test_parse_text_resume(tmp_path):
    resume_path = tmp_path / "resume.txt"
    resume_path.write_text(
        "Office administrator with scheduling, payroll, and data entry experience.",
        encoding="utf-8",
    )

    parsed = parse_resume(str(resume_path))

    assert parsed["file_name"] == "resume.txt"
    assert parsed["file_type"] == "txt"
    assert parsed["word_count"] == 9
    assert "payroll" in parsed["raw_text"]


def test_parse_docx_includes_table_text(tmp_path):
    from docx import Document

    resume_path = tmp_path / "resume.docx"
    doc = Document()
    doc.add_paragraph("Main resume body")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Payroll"
    table.cell(0, 1).text = "QuickBooks"
    doc.save(resume_path)

    parsed = parse_resume(str(resume_path))

    assert "Main resume body" in parsed["raw_text"]
    assert "Payroll" in parsed["raw_text"]
    assert "QuickBooks" in parsed["raw_text"]
    assert parsed["file_type"] == "docx"
