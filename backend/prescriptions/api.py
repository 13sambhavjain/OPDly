from django.db.models.functions import Lower
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router, Status
from ninja.errors import HttpError

from accounts.security import doctor_auth, nurse_auth
from activity.log import record
from visits.services import check_list_ids

from .models import PrescriptionSet
from .schemas import SetIn, SetOut, set_out

router = Router(tags=["prescription sets"], auth=nurse_auth)


@router.get("", response=list[SetOut])
def list_sets(request: HttpRequest):
    """The clinic's prescription sets. Everyone on staff can apply them."""
    sets = PrescriptionSet.objects.filter(clinic=request.auth.clinic).select_related("created_by")
    return [set_out(s) for s in sets]


def _check(request: HttpRequest, data: SetIn, editing: PrescriptionSet | None = None):
    """Do every check before writing anything."""
    clinic = request.auth.clinic
    check_list_ids(clinic.pk, data.medicines, data.tests, data.procedures)
    same_name = PrescriptionSet.objects.filter(clinic=clinic).annotate(lower=Lower("name"))
    if editing is not None:
        same_name = same_name.exclude(pk=editing.pk)
    if same_name.filter(lower=data.name.lower()).exists():
        raise HttpError(409, f"There is already a set called {data.name}.")
    if not (data.medicines or data.precautions or data.procedures or data.tests):
        raise HttpError(422, "A set needs at least one medicine, precaution, procedure or test.")


def _fill(found: PrescriptionSet, data: SetIn):
    rows = data.model_dump(mode="json")
    for field in ("name", "tags", "medicines", "precautions", "procedures", "tests"):
        setattr(found, field, rows[field])


@router.post("", response={201: SetOut}, auth=doctor_auth)
def create_set(request: HttpRequest, data: SetIn):
    """A doctor saves a set, made on the sets screen or from a visit."""
    _check(request, data)
    found = PrescriptionSet(clinic=request.auth.clinic, created_by=request.auth)
    _fill(found, data)
    found.save()
    record(request, "set_saved", set=found.pk, name=found.name, new=True)
    return Status(201, set_out(found))


def _set(request: HttpRequest, set_id: int) -> PrescriptionSet:
    return get_object_or_404(
        PrescriptionSet.objects.select_related("created_by"), pk=set_id, clinic=request.auth.clinic
    )


@router.put("/{set_id}", response=SetOut, auth=doctor_auth)
def update_set(request: HttpRequest, set_id: int, data: SetIn):
    found = _set(request, set_id)
    _check(request, data, editing=found)
    _fill(found, data)
    found.save()
    record(request, "set_saved", set=found.pk, name=found.name)
    return set_out(found)


@router.delete("/{set_id}", response={204: None}, auth=doctor_auth)
def delete_set(request: HttpRequest, set_id: int):
    """Visits that used the set keep their rows: applying a set copies them."""
    found = _set(request, set_id)
    # A set is the doctor's own list, not a patient's, so its name stays in the log.
    record(request, "set_deleted", set=found.pk, name=found.name)
    found.delete()
    return Status(204, None)
