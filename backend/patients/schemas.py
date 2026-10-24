from datetime import date

from ninja import Schema

from .models import Patient
from .services import age_display


class PatientOut(Schema):
    id: int
    clinic_patient_id: str
    name: str
    date_of_birth: date
    dob_approximate: bool
    age: str
    gender: str
    place: str
    phone: str


def patient_out(patient: Patient, today: date) -> PatientOut:
    return PatientOut(
        id=patient.pk,
        clinic_patient_id=patient.clinic_patient_id,
        name=patient.name,
        date_of_birth=patient.date_of_birth,
        dob_approximate=patient.dob_approximate,
        age=age_display(patient.date_of_birth, today, patient.dob_approximate),
        gender=patient.gender,
        place=patient.place,
        phone=patient.phone,
    )
