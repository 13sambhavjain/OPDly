"""Getting the text out of a file, and what the rules provider makes of it."""

import shutil

import pytest

from opdly_extraction import reading
from opdly_extraction.providers import Unreadable, get
from opdly_extraction.schemas import Hints


def pdf_with(lines: list[str]) -> bytes:
    """A one-page PDF with these lines of text, written by hand."""
    text = "BT /F1 12 Tf 72 720 Td 16 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(text)} >>\nstream\n{text}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


def test_a_pdfs_own_text_is_read():
    data = pdf_with(["Date: 14/03/2024", "Tab Paracetamol 500 mg 1-0-1 x 3 days"])
    text = reading.text_of(data, "application/pdf")
    assert "Tab Paracetamol 500 mg 1-0-1 x 3 days" in text
    hints = Hints(medicines=["Paracetamol 500 mg tablet"])
    found = get("rules").from_file(data, "application/pdf", "prescription", hints)
    assert [(s.section, s.values.get("name") or s.values["date"]) for s in found] == [
        ("date", "2024-03-14"),
        ("medicines", "Paracetamol 500 mg tablet"),
    ]


def test_a_pdf_of_pictures_or_a_broken_one_says_so():
    with pytest.raises(Unreadable, match="no text in it"):
        reading.text_of(pdf_with([]), "application/pdf")
    with pytest.raises(Unreadable, match="couldn't be opened"):
        reading.text_of(b"not a pdf", "application/pdf")
    with pytest.raises(Unreadable, match="This kind of file"):
        reading.text_of(b"...", "text/plain")


def test_without_a_text_reader_a_photo_is_saved_unread(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(Unreadable, match="no text reader is installed"):
        reading.text_of(b"\xff\xd8\xff", "image/jpeg")
