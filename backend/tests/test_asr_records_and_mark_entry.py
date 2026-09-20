"""
tests/test_asr_records_and_mark_entry.py

ADDED with three spec features:
  - flagging inconsistencies between this system and the faculty's own
    records (the ASR's Program Action / Program Status),
  - exporting decision lists per stage (only new decisions, by decision,
    by academic plan),
  - entering marks directly instead of the spreadsheet round trip.
"""

from datetime import datetime, timezone

import pytest
from openpyxl import Workbook

from app.models import Application, ApplicantPathway, AuditLog, Mark, MarkStatus, User, UserRole
from app.services import application_service, decision_service, import_service, mark_service


def _asr_workbook(rows):
    """Rows: (campus_id, action, status, plan[, reason[, choice]]) — real ASR column names."""
    wb = Workbook()
    ws = wb.active
    ws.title = "ASR"
    ws.append(["Application Number", "Campus Id", "Academic Program Code", "Program Action",
               "Program Status", "Program Reason", "Choice", "First Name", "Last Name",
               "Email Address", "Academic Plan 1"])
    for i, row in enumerate(rows, start=1):
        campus_id, action, status, plan = row[:4]
        reason = row[4] if len(row) > 4 else None
        choice = row[5] if len(row) > 5 else "FRST"
        ws.append([i, campus_id, "SH001", action, status, reason, choice, "First", "Last", None, plan])
    return wb


# ══════════════════════════════════════════════════════════════════
# The ASR's Program Action / Program Status are stored on import
# ══════════════════════════════════════════════════════════════════

def test_asr_import_stores_program_action_and_status(db, program, admin_user):
    import_service.import_snapshot(
        db, [("asr.xlsx", _asr_workbook([("ASRREC001", "ddef", " Applicant ", "SH001CSC05", "HOD ")]))],
        program.id, admin_user.id,
    )
    application = db.query(Application).one()
    assert application.asr_program_action == "DDEF"
    assert application.asr_program_status == "APPLICANT"
    assert application.asr_program_reason == "HOD"
    assert application.asr_updated_at is not None


def test_asr_reimport_updates_codes_and_audits_the_change(db, program, admin_user):
    import_service.import_snapshot(
        db, [("asr.xlsx", _asr_workbook([("ASRREC002", "DDEF", "Applicant", "SH001CSC05", "HOD")]))],
        program.id, admin_user.id,
    )
    import_service.import_snapshot(
        db, [("asr.xlsx", _asr_workbook([("ASRREC002", "WAPP", "Cancelled", "SH001CSC05", "REJO")]))],
        program.id, admin_user.id,
    )
    application = db.query(Application).one()
    assert (application.asr_program_action, application.asr_program_status) == ("WAPP", "CANCELLED")
    logs = db.query(AuditLog).filter_by(table_name="Application", field_changed="asr_program_action").all()
    assert [(l.old_value, l.new_value) for l in logs] == [(None, "DDEF"), ("DDEF", "WAPP")]


def test_two_plan_rows_keep_the_most_advanced_outcome_and_first_choice_pathway(db, program, admin_user):
    """
    Real ASR pattern: accepted on the second-choice plan, denied on the first.
    The applicant's pathway comes from the first choice; the faculty state
    stored is the accepted one, not the denial.
    """
    import_service.import_snapshot(
        db, [("asr.xlsx", _asr_workbook([
            ("TWOROW001", "DENY", "Cancelled", "SH001CSC06", "COMP", "FRST"),
            ("TWOROW001", "DEIN", "Prematriculant", "SH001CSC05", "NDPC", "SCND"),
        ]))],
        program.id, admin_user.id,
    )
    application = db.query(Application).one()
    assert application.applicant.source == ApplicantPathway.CSC06
    assert application.asr_program_action == "DEIN"
    assert application_service.asr_state(
        application.asr_program_action, application.asr_program_status, application.asr_program_reason,
    ) == "conditional"


# ══════════════════════════════════════════════════════════════════
# Reading the faculty's state, and the mismatch rules
# ══════════════════════════════════════════════════════════════════

# Every action / status / reason combination found in the real CSC ASR files
# (October and December 2022), plus the fallbacks.
@pytest.mark.parametrize("action,status,reason,expected", [
    ("DDEF", "Applicant", "HOD", "pending"),
    ("DENY", "Cancelled", "ENRQ", "denied"),
    ("DENY", "Cancelled", "COMP", "denied"),
    ("DEIN", "Prematriculant", "NDPC", "conditional"),   # accepted a conditional offer
    ("DEIN", "Prematriculant", "NDPF", "firm"),          # accepted a firm offer
    ("COND", "Admitted", "TERT", "conditional"),
    ("COND", "Admitted", "CERT", "conditional"),
    ("ADMT", "Admitted", "FIRM", "firm"),
    ("WADM", "Cancelled", "CHNG", "withdrawn"),
    ("WAPP", "Cancelled", "REJO", "withdrawn"),
    ("DATA", "Admitted", "CONF", "admitted"),            # read from the status
    ("DEIN", "Prematriculant", None, "admitted"),        # accepted, kind unknown
    (None, "CN", None, "withdrawn"),                     # PeopleSoft short codes still work
    ("XXXX", None, None, None),                          # unknown code — never guessed
    (None, None, None, None),
])
def test_asr_state(action, status, reason, expected):
    assert application_service.asr_state(action, status, reason) == expected


@pytest.mark.parametrize("decision,exported,state,flagged", [
    ("Firm Offer", False, "withdrawn", True),
    ("Deny: Not competitive", False, "withdrawn", False),
    (None, False, "firm", True),
    ("Under Review", False, "denied", True),
    ("Deny: Not competitive", False, "conditional", True),
    ("Firm Offer", False, "denied", True),
    ("Firm Offer", False, "conditional", True),
    ("Conditional Offer", False, "firm", True),
    ("Conditional Offer", False, "admitted", False),  # offer of unknown kind — agrees
    ("Firm Offer", True, "pending", True),      # sent, not yet processed
    ("Firm Offer", False, "pending", False),    # not sent yet — nothing wrong
    ("Firm Offer", False, "firm", False),       # agrees
    ("Conditional Offer: Change application from CSC05 to CSC06", False, "conditional", False),
    ("Firm Offer", False, None, False),         # unknown faculty state
])
def test_asr_mismatch_rules(decision, exported, state, flagged):
    exported_at = datetime.now(timezone.utc) if exported else None
    assert (application_service.asr_mismatch(decision, exported_at, state) is not None) == flagged


def _decided(db, admin_user, make_applicant, make_application, student_number, decision,
             action=None, status=None, source=ApplicantPathway.CSC05):
    application = make_application(make_applicant(student_number, source=source))
    application.asr_program_action = action
    application.asr_program_status = status
    decision_service.record_decision(db, application.id, decision, "convener_decision", None, admin_user.id)
    db.flush()
    return application


def test_find_asr_mismatches_lists_only_disagreements(db, program, admin_user, make_applicant, make_application):
    _decided(db, admin_user, make_applicant, make_application, "MIS001", "Firm Offer", "WAPP")
    _decided(db, admin_user, make_applicant, make_application, "MIS002", "Firm Offer", "ADMT", "Admitted")

    mismatches = application_service.find_asr_mismatches(db, program.id)

    assert [m["Campus Id"] for m in mismatches] == ["MIS001"]
    assert mismatches[0]["Issue"] == "Withdrawn or cancelled in faculty records"


def test_mismatches_endpoint(client, db, program, admin_user, make_applicant, make_application):
    _decided(db, admin_user, make_applicant, make_application, "MIS003", "Deny: Not competitive", "ADMT")
    response = client.get(f"/api/decisions/mismatches/{program.id}")
    assert response.status_code == 200
    assert response.json()[0]["Campus Id"] == "MIS003"


# ══════════════════════════════════════════════════════════════════
# Export per stage: only new decisions, by decision, by plan
# ══════════════════════════════════════════════════════════════════

def test_only_new_skips_exported_and_already_reflected(db, program, admin_user, make_applicant, make_application):
    _decided(db, admin_user, make_applicant, make_application, "NEW001", "Firm Offer")               # new
    _decided(db, admin_user, make_applicant, make_application, "NEW002", "Firm Offer", "ADMT", "Admitted")  # already in ASR
    sent = _decided(db, admin_user, make_applicant, make_application, "NEW003", "Deny: Not competitive")
    decision_service.export_to_asr(db, program.id, admin_user.id)  # sends all three once

    # NEW001 and NEW003 were just exported, NEW002 is reflected in the ASR —
    # nothing new until a decision changes.
    assert application_service.export_decision_list(db, program.id, only_new=True) == []

    decision_service.record_decision(db, sent.id, "Conditional Offer", "convener_decision", None, admin_user.id)
    db.flush()
    rows = application_service.export_decision_list(db, program.id, only_new=True)
    assert [(r["Campus Id"], r["Decision"]) for r in rows] == [("NEW003", "Conditional Offer")]


def test_export_filters_by_decision_and_plan(db, program, admin_user, make_applicant, make_application):
    _decided(db, admin_user, make_applicant, make_application, "FIL001", "Firm Offer")
    _decided(db, admin_user, make_applicant, make_application, "FIL002", "Deny: Not competitive")
    _decided(db, admin_user, make_applicant, make_application, "FIL003", "Firm Offer",
             source=ApplicantPathway.CSC06)

    by_decision = application_service.export_decision_list(db, program.id, decisions=["Firm Offer"])
    assert sorted(r["Campus Id"] for r in by_decision) == ["FIL001", "FIL003"]

    by_both = application_service.export_decision_list(
        db, program.id, decisions=["Firm Offer"], academic_plan="SH001CSC06",
    )
    assert [r["Campus Id"] for r in by_both] == ["FIL003"]


def test_filtered_export_marks_only_what_it_wrote(client, db, program, admin_user, make_applicant, make_application):
    firm = _decided(db, admin_user, make_applicant, make_application, "EXP001", "Firm Offer")
    deny = _decided(db, admin_user, make_applicant, make_application, "EXP002", "Deny: Not competitive")

    response = client.post(f"/api/decisions/export/{program.id}", params={"decision": ["Firm Offer"]})

    assert response.status_code == 200
    assert response.json()["exported_count"] == 1
    assert decision_service.get_latest_decision(db, firm.id).exported_at is not None
    assert decision_service.get_latest_decision(db, deny.id).exported_at is None


# ══════════════════════════════════════════════════════════════════
# Direct mark entry
# ══════════════════════════════════════════════════════════════════

def test_enter_uct_mark_creates_update_and_clear(db, admin_user, make_applicant):
    applicant = make_applicant("ENT001", source=ApplicantPathway.CSC05)

    mark = mark_service.set_course_mark(db, applicant.id, "CSC2001F", 72.0, admin_user.id)
    assert (mark.course_id, mark.mark, mark.status) == ("CSC2001F", 72.0, MarkStatus.VERIFIED)

    mark_service.set_course_mark(db, applicant.id, "CSC2001F", 75.0, admin_user.id)
    assert db.query(Mark).filter_by(applicant_id=applicant.id).one().mark == 75.0

    mark_service.set_course_mark(db, applicant.id, "CSC2001F", None, admin_user.id)
    assert db.query(Mark).filter_by(applicant_id=applicant.id).count() == 0


def test_enter_external_mark_is_keyed_like_the_importer(db, admin_user, make_applicant):
    applicant = make_applicant("ENT002", source=ApplicantPathway.CSC06)
    mark = mark_service.set_course_mark(db, applicant.id, "CSC3002F", 81.0, admin_user.id)
    assert (mark.course_id, mark.course_name) == (None, "CSC3002F")


def test_entering_over_a_rejected_mark_makes_it_verified(db, admin_user, make_applicant, make_mark):
    applicant = make_applicant("ENT003", source=ApplicantPathway.CSC05)
    make_mark(applicant, 40.0, course_id="CSC2002S", status=MarkStatus.REJECTED)

    mark = mark_service.set_course_mark(db, applicant.id, "CSC2002S", 64.0, admin_user.id)

    assert (mark.mark, mark.status, mark.verified) == (64.0, MarkStatus.VERIFIED, True)


@pytest.mark.parametrize("course,value", [("CSC9999X", 60.0), ("CSC2001F", 101.0), ("CSC2001F", -1.0)])
def test_enter_mark_rejects_bad_input(db, admin_user, make_applicant, course, value):
    applicant = make_applicant("ENT004")
    with pytest.raises(ValueError):
        mark_service.set_course_mark(db, applicant.id, course, value, admin_user.id)


def test_marks_grid_shows_courses_and_top3_average(db, program, admin_user, make_applicant, make_application):
    applicant = make_applicant("GRID001", source=ApplicantPathway.CSC05)
    make_application(applicant)
    for course, value in [("CSC2001F", 80.0), ("CSC2002S", 70.0), ("CSC3002F", 60.0), ("CSC3003S", 40.0)]:
        mark_service.set_course_mark(db, applicant.id, course, value, admin_user.id)

    [row] = mark_service.marks_grid(db, program.id, "csc05")

    assert row["marks"]["CSC3003S"]["mark"] == 40.0
    assert row["average"] == 70.0


def test_mark_entry_api_validates_range(client, db, make_applicant):
    applicant = make_applicant("API001")
    response = client.put(f"/api/marks/applicant/{applicant.id}/course/CSC2001F", json={"mark": 150})
    assert response.status_code == 422


def test_committee_member_can_enter_marks(client, db, make_applicant):
    from app.dependencies import get_current_user
    from app.main import app

    member = User(email="cm@test.local", username="cm", hashed_password="x",
                  full_name="Committee Member", role=UserRole.COMMITTEE_MEMBER, is_active=True)
    db.add(member)
    db.flush()
    app.dependency_overrides[get_current_user] = lambda: member
    applicant = make_applicant("API002", source=ApplicantPathway.CSC06)

    response = client.put(f"/api/marks/applicant/{applicant.id}/course/CSC2001F", json={"mark": 68})

    assert response.status_code == 200
    assert response.json()["mark"] == 68
