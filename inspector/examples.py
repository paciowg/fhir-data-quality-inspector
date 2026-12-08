"""Realistic but entirely synthetic TOC resources and deliberate negative cases."""
from __future__ import annotations

import json
import uuid

from .common import RUNTIME, config, now
from .source import DEMO_SCOPE

SCENARIOS = ("baseline", "invalid-code", "wrong-display", "wrong-binding", "missing-status", "broken-reference")
LOINC, SNOMED = "http://loinc.org", "http://snomed.info/sct"


def coding(system: str, code: str, display: str | None = None) -> dict:
    return {"system": system, "code": code, **({"display": display} if display else {})}


def concept(system: str, code: str, display: str | None = None) -> dict:
    return {"coding": [coding(system, code, display)]}


def generate(scenario: str = "baseline", suffix: str | None = None) -> tuple[dict, dict]:
    if scenario not in SCENARIOS:
        raise ValueError("Unknown example scenario")
    cfg = config()
    suffix = suffix or uuid.uuid4().hex[:12]
    prefix = "dqi-" + suffix
    base, timestamp = cfg["fhirBase"], now()
    profiles = cfg["profiles"]
    def ref(kind, name):
        return {"reference": f"{base}/{kind}/{prefix}-{name}"}
    def resource(kind, key, **fields):
        return {"resourceType": kind, "id": f"{prefix}-{key}", **fields}
    def narrative(text):
        return {"status": "generated", "div": '<div xmlns="http://www.w3.org/1999/xhtml">' + text + '</div>'}
    patient = resource("Patient", "patient", active=True,
        identifier=[{"system": "https://example.org/dqi/synthetic-patients", "value": prefix}],
        name=[{"use": "official", "family": "Morgan-SYNTHETIC", "given": ["Alex"]}],
        gender="female", birthDate="1948-03-12",
        telecom=[{"system": "phone", "value": "555-0100", "use": "home"}],
        address=[{"line": ["100 Synthetic Way"], "city": "Baltimore", "state": "MD", "postalCode": "21201", "country": "US"}])
    org = resource("Organization", "org", active=True, name="Cedar Grove Rehabilitation - SYNTHETIC",
        identifier=[{"system": "https://example.org/dqi/organizations", "value": prefix}],
        telecom=[{"system": "phone", "value": "555-0101"}], address=patient["address"])
    practitioner = resource("Practitioner", "clinician", active=True,
        identifier=[{"system": "https://example.org/dqi/providers", "value": prefix}],
        name=[{"family": "Reed-SYNTHETIC", "given": ["Jamie"]}])
    role = resource("PractitionerRole", "role", practitioner=ref("Practitioner", "clinician"),
        organization=ref("Organization", "org"), active=True,
        code=[concept("http://terminology.hl7.org/CodeSystem/practitioner-role", "doctor", "Doctor")])
    encounter = resource("Encounter", "encounter", status="finished", **{"class": coding("http://terminology.hl7.org/CodeSystem/v3-ActCode", "IMP", "inpatient encounter")},
        type=[concept(SNOMED, "185349003", "Encounter for check up")], subject=ref("Patient", "patient"),
        period={"start": "2026-09-14T09:00:00Z", "end": "2026-09-21T12:00:00Z"}, serviceProvider=ref("Organization", "org"))
    condition = resource("Condition", "diabetes", subject=ref("Patient", "patient"),
        clinicalStatus=concept("http://terminology.hl7.org/CodeSystem/condition-clinical", "active", "Active"),
        verificationStatus=concept("http://terminology.hl7.org/CodeSystem/condition-ver-status", "confirmed", "Confirmed"),
        category=[concept("http://terminology.hl7.org/CodeSystem/condition-category", "problem-list-item", "Problem List Item")],
        code=concept(SNOMED, "44054006", "Type 2 diabetes mellitus"), onsetDateTime="2014-04-01")
    allergy = resource("AllergyIntolerance", "allergy", patient=ref("Patient", "patient"),
        clinicalStatus=concept("http://terminology.hl7.org/CodeSystem/allergyintolerance-clinical", "active", "Active"),
        verificationStatus=concept("http://terminology.hl7.org/CodeSystem/allergyintolerance-verification", "confirmed", "Confirmed"),
        type="allergy", category=["medication"], criticality="high",
        code=concept("http://www.nlm.nih.gov/research/umls/rxnorm", "7980", "penicillin G"),
        reaction=[{"manifestation": [concept(SNOMED, "271807003", "Eruption of skin")]}])
    medication = resource("MedicationStatement", "medication", status="active", subject=ref("Patient", "patient"),
        medicationCodeableConcept=concept("http://www.nlm.nih.gov/research/umls/rxnorm", "860975", "24 HR metformin hydrochloride 500 MG Extended Release Oral Tablet"),
        effectivePeriod={"start": "2026-09-14"}, informationSource=ref("Practitioner", "clinician"),
        dosage=[{"text": "Take one extended-release tablet by mouth daily with a meal.",
                 "route": concept(SNOMED, "26643006", "Oral route"),
                 "timing": {"repeat": {"frequency": 1, "period": 1, "periodUnit": "d"}},
                 "doseAndRate": [{"doseQuantity": {"value": 1, "unit": "tablet", "system": "http://unitsofmeasure.org", "code": "{tbl}"}}]}])
    def observation(name, code, display, value, category="vital-signs"):
        return resource("Observation", name, status="final", code=concept(LOINC, code, display),
            category=[concept("http://terminology.hl7.org/CodeSystem/observation-category", category)],
            subject=ref("Patient", "patient"), encounter=ref("Encounter", "encounter"),
            effectiveDateTime="2026-09-21T10:00:00Z", performer=[ref("Practitioner", "clinician")], **value)
    heart = observation("heart-rate", "8867-4", "Heart rate", {"valueQuantity": {"value": 76, "unit": "beats/minute", "system": "http://unitsofmeasure.org", "code": "/min"}})
    a1c = observation("a1c", "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", {"valueQuantity": {"value": 7.2, "unit": "%", "system": "http://unitsofmeasure.org", "code": "%"}}, "laboratory")
    smoking = observation("smoking", "72166-2", "Tobacco smoking status", {"valueCodeableConcept": concept(SNOMED, "266919005", "Never smoked tobacco")}, "social-history")
    function = observation("walking", "83204-8", "Walk 10 feet - functional ability during 3 day assessment period [CMS Assessment]", {"valueCodeableConcept": {**concept(LOINC, "LA28225-3"), "text": "Needs supervision or touching assistance"}}, "survey")
    immunization = resource("Immunization", "flu", status="completed", vaccineCode=concept("http://hl7.org/fhir/sid/cvx", "140", "Influenza, split virus, trivalent, PF"), patient=ref("Patient", "patient"), occurrenceDateTime="2025-10-15", primarySource=True)
    procedure = resource("Procedure", "therapy", status="completed", subject=ref("Patient", "patient"), code=concept(SNOMED, "91251008", "Physical therapy procedure"), performedDateTime="2026-09-20")
    goal = resource("Goal", "goal", lifecycleStatus="active", description={"text": "Walk safely to the bathroom using a walker with supervision."}, subject=ref("Patient", "patient"), target=[{"dueDate": "2026-10-05"}])
    careplan = resource("CarePlan", "plan", status="active", intent="plan", subject=ref("Patient", "patient"),
        category=[concept("http://hl7.org/fhir/us/core/CodeSystem/careplan-category", "assess-plan", "Assessment and Plan of Treatment")], goal=[ref("Goal", "goal")], text=narrative("Synthetic rehabilitation plan: physical therapy and medication review."))
    resources = [patient, org, practitioner, role, encounter, condition, allergy, medication, heart, a1c, smoking, function, immunization, procedure, goal, careplan]
    section_entries = {"allergies": [ref("AllergyIntolerance", "allergy")], "functional_status": [ref("Observation", "walking")],
        "immunizations": [ref("Immunization", "flu")], "medications": [ref("MedicationStatement", "medication")],
        "plan_of_care": [ref("CarePlan", "plan"), ref("Goal", "goal")], "problems": [ref("Condition", "diabetes")],
        "procedures": [ref("Procedure", "therapy")], "reason_for_referral": [ref("Condition", "diabetes")],
        "clinical_results": [ref("Observation", "a1c")], "social_history": [ref("Observation", "smoking")], "vital_signs": [ref("Observation", "heart-rate")]}
    profile_path = RUNTIME / "baseline/home/.fhir/packages/hl7.fhir.us.pacio-toc#1.0.0/package/StructureDefinition-TOC-Composition.json"
    definition = json.loads(profile_path.read_text())
    sections = []
    for element in definition["differential"]["element"]:
        if element["id"].startswith("Composition.section:") and element["id"].endswith(".code"):
            name = element["id"].split(":")[1].split(".")[0]
            section = {"title": name.replace("_", " ").title(), "code": element["patternCodeableConcept"],
                       "text": narrative("Synthetic " + name.replace("_", " ") + " information for prototype testing.")}
            if name in section_entries:
                section["entry"] = section_entries[name]
            else:
                section["emptyReason"] = concept("http://terminology.hl7.org/CodeSystem/list-empty-reason", "unavailable", "Unavailable")
                section["text"] = narrative("Information not supplied in this synthetic fixture; no clinical absence is asserted.")
            sections.append(section)
    composition = resource("Composition", "composition", meta={"profile": [profiles["Composition"]]},
        language="en-US", identifier={"system": "https://example.org/dqi/documents", "value": prefix}, status="final",
        type=concept(LOINC, "18761-7", "Transfer Summary Note"), category=[concept(LOINC, "18761-7", "Transfer Summary Note")],
        subject=ref("Patient", "patient"), encounter=ref("Encounter", "encounter"), date=timestamp,
        author=[ref("PractitionerRole", "role")], title="Synthetic rehabilitation transition summary", custodian=ref("Organization", "org"), section=sections)
    if scenario == "invalid-code": heart["code"] = concept(LOINC, "NOT-A-LOINC-CODE", "Invalid synthetic code")
    if scenario == "wrong-display": heart["code"]["coding"][0]["display"] = "Body weight"
    if scenario == "wrong-binding": allergy["clinicalStatus"] = concept("http://terminology.hl7.org/CodeSystem/condition-clinical", "active", "Active")
    if scenario == "missing-status": del heart["status"]
    if scenario == "broken-reference": section_entries["medications"][0]["reference"] += "-missing"
    tags = [{"system": cfg["demoTagSystem"], "code": DEMO_SCOPE}, {"system": cfg["demoTagSystem"], "code": scenario}]
    bundle = resource("Bundle", "bundle", meta={"profile": [profiles["Bundle"]], "tag": tags}, type="document",
        identifier={"system": "https://example.org/dqi/documents", "value": prefix}, timestamp=timestamp,
        entry=[{"fullUrl": f"{base}/{r['resourceType']}/{r['id']}", "resource": r} for r in [composition, *resources]])
    reference = resource("DocumentReference", "index", meta={"profile": [profiles["DocumentReference"]], "tag": tags},
        status="current", docStatus="final", type=concept(LOINC, "18761-7", "Transfer Summary Note"),
        category=[concept("http://hl7.org/fhir/us/core/CodeSystem/us-core-documentreference-category", "clinical-note", "Clinical Note")],
        subject=ref("Patient", "patient"), date=timestamp, author=[ref("PractitionerRole", "role")], custodian=ref("Organization", "org"),
        description="SYNTHETIC Inspector POC: " + scenario,
        content=[{"attachment": {"contentType": "application/fhir+json", "url": f"{base}/Bundle/{bundle['id']}", "title": composition["title"], "creation": timestamp}}],
        context={"encounter": [ref("Encounter", "encounter")], "period": encounter["period"]})
    return bundle, reference
