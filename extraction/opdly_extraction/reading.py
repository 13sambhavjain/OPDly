"""Getting the text out of a file: a PDF's own text, or a photo's through OCR."""

import io
import shutil
import subprocess
import tempfile

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .providers import Unreadable

# Old records are a page or two. More than this is not read.
MAX_PAGES = 5
OCR_SECONDS = 60


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def text_of(data: bytes, content_type: str) -> str:
    """The text in the file. Raises Unreadable when there is none to get."""
    if content_type == "application/pdf":
        return _pdf_text(data)
    if content_type.startswith("image/"):
        return _image_text(data, content_type)
    raise Unreadable("This kind of file can't be read automatically. It is saved as it is.")


def _pdf_text(data: bytes) -> str:
    try:
        pages = PdfReader(io.BytesIO(data)).pages
        text = "\n".join(page.extract_text() or "" for page in pages[:MAX_PAGES])
    except (PyPdfError, ValueError, OSError) as exc:
        raise Unreadable("This PDF couldn't be opened. It is saved as it is.") from exc
    if not text.strip():
        # A PDF made by a scanner is pictures of pages.
        raise Unreadable(
            "This PDF has no text in it, only pictures of pages. Add a photo of the page instead."
        )
    return text


def _image_text(data: bytes, content_type: str) -> str:
    if not ocr_available():
        raise Unreadable(
            "Photos can't be read on this server: no text reader is installed. "
            "The scan is saved as it is."
        )
    suffix = "." + content_type.split("/")[-1]
    with tempfile.NamedTemporaryFile(suffix=suffix) as image:
        image.write(data)
        image.flush()
        try:
            # --psm 6: one block of text, which keeps a prescription's lines whole.
            done = subprocess.run(
                ["tesseract", image.name, "stdout", "--psm", "6"],
                capture_output=True,
                timeout=OCR_SECONDS,
                check=True,
            )
        except (subprocess.SubprocessError, OSError) as exc:
            raise Unreadable("This photo couldn't be read. It is saved as it is.") from exc
    text = done.stdout.decode("utf-8", errors="replace")
    if not text.strip():
        raise Unreadable("No printed text was found in this photo. It is saved as it is.")
    return text
