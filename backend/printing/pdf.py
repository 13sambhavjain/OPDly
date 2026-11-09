"""Turning a printed page's HTML into an A4 PDF with WeasyPrint (D-0006)."""

from django.template.loader import render_to_string

from .services import Document


def render_html(doc: Document) -> str:
    return render_to_string("printing/visit.html", {"doc": doc})


def render_pdf(html: str) -> bytes:
    # Imported here, not at the top: WeasyPrint needs Pango, and only printing does.
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher

    # The page carries everything it shows (the QR code is a data: URL). Fetching
    # nothing else means text typed into a visit can never make the server load a URL.
    fetcher = URLFetcher(allowed_protocols={"data"})
    return HTML(string=html, url_fetcher=fetcher).write_pdf()
