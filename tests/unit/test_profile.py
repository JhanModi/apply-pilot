import zipfile
from pathlib import Path

import pytest

from applypilot.errors import ProfileError
from applypilot.rag.profile import is_example, load_profile


def write_pdf(path: Path, lines: list[str]) -> None:
    """A minimal one-page PDF with one text line per entry."""
    shown = " ".join(
        f"({line.replace('(', '[').replace(')', ']')}) Tj 0 -14 Td" for line in lines
    ).encode("cp1252")  # the bullet sign is one byte in this encoding
    stream = b"BT /F1 11 Tf 72 720 Td " + shown + b" ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    pdf, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    pdf += b"xref\n0 6\n0000000000 65535 f \n%strailer\n<< /Size 6 /Root 1 0 R >>\n" % table
    path.write_bytes(pdf + b"startxref\n%d\n%%%%EOF" % pdf.index(b"xref"))


BULLET = "<w:pPr><w:numPr><w:numId w:val='{}'/></w:numPr></w:pPr>"


def write_docx(path: Path, body: str) -> None:
    with zipfile.ZipFile(path, "w") as docx:
        docx.writestr(
            "word/document.xml",
            "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'"
            " xmlns:mc='http://schemas.openxmlformats.org/markup-compatibility/2006'>"
            f"<w:body>{body}</w:body></w:document>",
        )


def paragraph(text: str, list_id: int | None = None) -> str:
    in_list = "" if list_id is None else BULLET.format(list_id)
    return f"<w:p>{in_list}<w:r><w:t>{text}</w:t></w:r></w:p>"


def test_a_pdf_gives_one_line_per_bullet(tmp_path: Path) -> None:
    write_pdf(
        tmp_path / "resume.pdf",
        [
            "Projects",
            "\u2022 Built an API with Python, which improved problem-",
            "solving and cut the",
            "loading time by 30%",
            "\u2022 Wrote tests",
            "Work Experience",
        ],
    )
    assert load_profile(tmp_path)[0].text == (
        "Projects\n- Built an API with Python, which improved problem-solving and cut the loading "
        "time by 30%\n- Wrote tests\nWork Experience"
    )


def test_a_word_file_gives_its_lists_tables_and_text_boxes(tmp_path: Path) -> None:
    box = f"<w:txbxContent>{paragraph('Skills: SQL')}</w:txbxContent>"
    write_docx(
        tmp_path / "resume.docx",
        f"<w:p><mc:AlternateContent><mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback>"
        "</mc:AlternateContent><w:r><w:t>GPA</w:t><w:tab/><w:t>3.7</w:t><w:br/><w:t>2027</w:t>"
        "</w:r></w:p>"
        + paragraph("Built an API", list_id=1)
        + paragraph("Education", list_id=0)
        + f"<w:tbl><w:tr><w:tc>{paragraph('Python')}</w:tc></w:tr></w:tbl>",
    )
    assert load_profile(tmp_path)[0].text == (
        "Skills: SQL\nGPA 3.7\n2027\n- Built an API\nEducation\nPython"
    )


def test_a_scan_or_a_broken_file_is_an_error_not_an_empty_resume(tmp_path: Path) -> None:
    write_pdf(tmp_path / "scan.pdf", [])
    with pytest.raises(ProfileError, match=r"scan\.pdf has no text in it"):
        load_profile(tmp_path)
    (tmp_path / "scan.pdf").write_bytes(b"not a pdf")
    with pytest.raises(ProfileError, match="damaged"):
        load_profile(tmp_path)
    (tmp_path / "scan.pdf").unlink()
    (tmp_path / "resume.docx").write_bytes(b"not a zip")
    with pytest.raises(ProfileError, match=r"resume\.docx is not a readable Word file"):
        load_profile(tmp_path)


def test_a_resume_in_another_format_is_an_error_not_skipped(tmp_path: Path) -> None:
    (tmp_path / "example_resume.md").write_text("Alex Example", encoding="utf-8")
    (tmp_path / "resume.doc").write_bytes(b"old Word")
    with pytest.raises(ProfileError, match=r"resume\.doc is in a format that can't be read"):
        load_profile(tmp_path)


def test_the_example_is_used_only_until_you_add_a_file(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("How to use this folder", encoding="utf-8")
    (tmp_path / "example_resume.md").write_text("Alex Example", encoding="utf-8")
    (tmp_path / "~$resume.docx").write_bytes(b"Word has it open")
    (tmp_path / "photo.png").write_bytes(b"ignored")
    example = load_profile(tmp_path)
    assert [doc.text for doc in example] == ["Alex Example"]
    assert is_example(example)

    write_pdf(tmp_path / "resume.pdf", ["Sam Student"])
    own = load_profile(tmp_path)
    assert [doc.text for doc in own] == ["Sam Student"]
    assert not is_example(own)
    assert not is_example([])
