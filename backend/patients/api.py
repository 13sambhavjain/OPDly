from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router

from accounts.security import nurse_auth

from .models import Patient
from .schemas import PatientOut, patient_out
from .services import search_patients

router = Router(tags=["patients"], auth=nurse_auth)


@router.get("", response=list[PatientOut])
def list_patients(request: HttpRequest, q: str = ""):
    """Search by name, phone or patient ID."""
    clinic = request.auth.clinic
    today = clinic.local_now().date()
    return [patient_out(p, today) for p in search_patients(clinic, q)]


@router.get("/{patient_id}", response=PatientOut)
def get_patient(request: HttpRequest, patient_id: int):
    clinic = request.auth.clinic
    patient = get_object_or_404(Patient, pk=patient_id, clinic=clinic)
    return patient_out(patient, clinic.local_now().date())
