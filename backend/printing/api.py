from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from ninja import Router
from ninja.errors import HttpError

from accounts.security import nurse_auth
from activity.log import record
from visits.models import Visit

from . import pdf, services

router = Router(tags=["printing"], auth=nurse_auth)


@router.get("/visits/{visit_id}")
def print_visit(
    request: HttpRequest,
    visit_id: int,
    kind: services.Kind = "patient_copy",
    earlier: services.Earlier = "none",
    prescription: bool = True,
    receipt: bool = False,
    download: bool = False,
    output: str = "pdf",
):
    """A visit as an A4 PDF to print or download (requirements §8).

    - `kind`: the patient's copy, without what the clinic hides from it, or the
      full record for the clinic.
    - `earlier`: earlier finished visits to add, newest first.
    - `receipt`: add the bill as a receipt, for staff who see the cost.
    - `download`: save it instead of opening it in the browser.
    - `output=html`: the same page as HTML, to check what it holds.

    Anyone on staff can print, in any state: an unfinished visit says so on the page.
    """
    if output not in ("pdf", "html"):
        raise HttpError(422, "output is pdf or html.")
    visit = get_object_or_404(
        Visit.objects.select_related("patient", "clinic", "doctor"),
        pk=visit_id,
        clinic=request.auth.clinic,
    )
    options = services.Options(
        kind=kind, earlier=earlier, prescription=prescription, receipt=receipt
    )
    try:
        doc = services.document(visit, request.auth, options)
    except services.PrintError as exc:
        raise HttpError(exc.status, exc.message) from exc
    html = pdf.render_html(doc)
    # A print is patient data leaving the app, so it is logged; reading a screen isn't.
    if output == "pdf":
        record(
            request,
            "printed",
            visit=visit,
            kind=kind,
            earlier=earlier,
            prescription=prescription,
            receipt=receipt,
            download=download,
        )
    if output == "html":
        response = HttpResponse(html, content_type="text/html; charset=utf-8")
    else:
        response = HttpResponse(pdf.render_pdf(html), content_type="application/pdf")
        disposition = "attachment" if download else "inline"
        response["Content-Disposition"] = f'{disposition}; filename="{services.filename(visit)}"'
    # Patient data: the browser keeps no copy of its own.
    response["Cache-Control"] = "no-store"
    return response
