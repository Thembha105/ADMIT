"""
tests/test_review_fixes.py

ADDED with the full-system review: one test per problem that was found and
fixed, so none of them can quietly come back.
"""

from openpyxl import Workbook

from app.models import (
    AdmissionDecision, ApplicantPathway, Application, AuditLog, Criteria, CommitteeVoteChoice,
    Mark, MarkStatus, User, UserRole,
)
from app.services import (
    applicant_service, committee_vote_service, criteria_service, decision_service,
    import_service, mark_service, stats_service, user_service,
)


def _criteria(db, program, admin_user, source=ApplicantPathway.CSC05, accept=70.0, reject=55.0, courses=None):
    c = Criteria(program_id=program.id, source=source, threshold_accept=accept,
                 threshold_reject=reject, set_by_id=admin_user.id,
                 weighting_rules={"included_courses": courses} if courses else None)
    db.add(c)
    db.flush()
    return c


def _member(db, name, active=True):
    user = User(email=f"{name}@t", username=name, hashed_password="x", full_name=name,
                role=UserRole.COMMITTEE_MEMBER, is_active=active)
    db.add(user)
    db.flush()
    return user


# ── Decisions follow criteria and marks ───────────────────────────────

def test_creating_criteria_classifies_applicants_immediately(client, db, program, make_applicant, make_application, make_uct_marks):
    from app.dependencies import get_current_user
    from app.main import app

    convener = User(email="cvc@t", username="cvc", hashed_password="x", full_name="Convener",
                    role=UserRole.CONVENER, is_active=True)
    db.add(convener)
    db.flush()
    app.dependency_overrides[get_current_user] = lambda: convener  # criteria are the convener's
    applicant = make_applicant("CRIT001")
    application = make_application(applicant)
    make_uct_marks(applicant, 90.0)

    response = client.post("/api/criteria/", json={
        "program_id": program.id, "source": "csc05", "threshold_accept": 70, "threshold_reject": 55,
    })

    assert response.status_code == 201
    assert decision_service.get_latest_decision(db, application.id).decision_status == "Firm Offer"


def test_entering_marks_updates_the_automated_decision(client, db, program, admin_user, make_applicant, make_application):
    _criteria(db, program, admin_user)
    applicant = make_applicant("MARKREC01")
    application = make_application(applicant)

    for course in ("CSC2001F", "CSC2002S", "CSC3002F"):
        assert client.put(f"/api/marks/applicant/{applicant.id}/course/{course}", json={"mark": 40}).status_code == 200
    assert decision_service.get_latest_decision(db, application.id).decision_status == "Deny: Not competitive"

    client.put(f"/api/marks/applicant/{applicant.id}/course/CSC3003S", json={"mark": 95})
    for course in ("CSC2001F", "CSC2002S"):
        client.put(f"/api/marks/applicant/{applicant.id}/course/{course}", json={"mark": 90})
    db.expire_all()
    assert decision_service.get_latest_decision(db, application.id).decision_status == "Firm Offer"


def test_recalculation_never_overwrites_the_conveners_decision(client, db, program, admin_user, make_applicant, make_application, make_uct_marks):
    applicant = make_applicant("CONVKEEP1")
    application = make_application(applicant)
    make_uct_marks(applicant, 95.0)
    decision_service.record_decision(db, application.id, "Conditional Offer", "convener_decision", None, admin_user.id)
    _criteria(db, program, admin_user)

    criteria_service.recalculate_program(db, program.id, admin_user.id)

    assert decision_service.get_latest_decision(db, application.id).decision_status == "Conditional Offer"


# ── The convener's decision type is set by the server ────────────────

def test_decision_type_is_always_convener_decision(client, db, program, admin_user, make_applicant, make_application):
    from app.dependencies import get_current_user
    from app.main import app

    convener = User(email="cv@t", username="cv", hashed_password="x", full_name="Convener",
                    role=UserRole.CONVENER, is_active=True)
    db.add(convener)
    db.flush()
    app.dependency_overrides[get_current_user] = lambda: convener
    application = make_application(make_applicant("TYPE001"))

    response = client.post("/api/decisions/", json={
        "application_id": application.id, "decision_status": "Firm Offer", "decision_type": "automated",
    })

    assert response.status_code == 201
    assert response.json()["decision_type"] == "convener_decision"
    assert db.get(Application, application.id).status.value == "ready_to_register"


def test_decision_for_missing_application_is_a_400(client, db):
    from app.dependencies import get_current_user
    from app.main import app

    convener = User(email="cv2@t", username="cv2", hashed_password="x", full_name="C",
                    role=UserRole.CONVENER, is_active=True)
    db.add(convener)
    db.flush()
    app.dependency_overrides[get_current_user] = lambda: convener

    response = client.post("/api/decisions/", json={"application_id": 99999, "decision_status": "Firm Offer"})

    assert response.status_code == 400


# ── Marks are validated, and UCT averages use only the four courses ───

def test_mark_over_100_is_refused(client, make_applicant):
    applicant = make_applicant("RANGE001")
    response = client.post("/api/marks/", json={
        "applicant_id": applicant.id, "source": "uct", "course_id": "CSC2001F", "mark": 750,
    })
    assert response.status_code == 422


def test_imported_mark_over_100_is_skipped():
    parsed, invalid = import_service._parse_uct_marks_sheet([
        {"Student ID": "S1", "CSC2001F": 150, "CSC2002S": 70},
    ])
    assert [p["mark"] for p in parsed] == [70.0]
    assert len(invalid) == 1


def test_uct_average_ignores_other_courses(db, make_applicant, make_mark):
    applicant = make_applicant("ONLY4001", source=ApplicantPathway.CSC05)
    for course, value in [("CSC2001F", 60.0), ("CSC2002S", 60.0), ("CSC3002F", 60.0), ("MAM1000W", 99.0)]:
        make_mark(applicant, value, course_id=course)
    assert mark_service.calculate_average(db, applicant.id) == 60.0


# ── Imports ────────────────────────────────────────────────────────────

def _asr(rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "ASR"
    ws.append(["Application Number", "Campus Id", "Academic Program Code", "Program Action",
               "Choice", "First Name", "Last Name", "Email Address", "Academic Plan 1"])
    for i, (campus_id, plan, choice) in enumerate(rows, start=1):
        ws.append([i, campus_id, "SH001", "DDEF", choice, "F", "L", None, plan])
    return wb


def _marks(rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "UCTMarks"
    ws.append(["Student ID", "CSC2001F", "CSC2002S", "CSC3002F", "CSC3003S"])
    for row in rows:
        ws.append(row)
    return wb


def test_marks_uploaded_before_the_asr_still_import(db, program, admin_user):
    result = import_service.import_snapshot(db, [
        ("marks.xlsx", _marks([["ORDER001", 70, 71, 72, 73]])),
        ("asr.xlsx", _asr([("ORDER001", "SH001CSC05", "FRST")])),
    ], program.id, admin_user.id)

    assert result.marks_created == 4
    assert db.query(Mark).count() == 4


def test_student_with_both_plans_is_flagged(db, program, admin_user):
    result = import_service.import_snapshot(db, [
        ("asr.xlsx", _asr([("BOTH0001", "SH001CSC05", "FRST"), ("BOTH0001", "SH001CSC06", "SCND")])),
    ], program.id, admin_user.id)

    reasons = [f.reason for f in result.flagged if f.student_number == "BOTH0001"]
    assert "Applied to more than one programme (CSC05 + CSC06)" in reasons


# ── Export download ────────────────────────────────────────────────────

def test_download_returns_exactly_the_export_run(client, db, program, admin_user, make_applicant, make_application):
    for sn, plan in [("DL000001", ApplicantPathway.CSC05), ("DL000002", ApplicantPathway.CSC06)]:
        application = make_application(make_applicant(sn, source=plan))
        decision_service.record_decision(db, application.id, "Firm Offer", "convener_decision", None, admin_user.id)

    full = client.post(f"/api/decisions/export/{program.id}").json()
    filtered = client.post(f"/api/decisions/export/{program.id}", params={"academic_plan": "SH001CSC05"}).json()
    assert full["file_name"] != filtered["file_name"]

    from io import BytesIO
    from openpyxl import load_workbook
    response = client.get(f"/api/decisions/export/{program.id}/download", params={"file": full["file_name"]})
    rows = list(load_workbook(BytesIO(response.content)).active.iter_rows(values_only=True))
    assert sorted(r[0] for r in rows[1:]) == ["DL000001", "DL000002"]


def test_download_refuses_paths_outside_the_export_folder(client, program):
    response = client.get(f"/api/decisions/export/{program.id}/download", params={"file": "../../etc/passwd"})
    assert response.status_code == 200  # falls back to a fresh build — never reads the path
    assert response.content[:2] == b"PK"  # an .xlsx, not the requested file


# ── Committee quorum only counts active members ───────────────────────

def test_vote_from_deactivated_member_does_not_count(db, program, admin_user, make_applicant, make_application):
    a, b, c = _member(db, "qa"), _member(db, "qb"), _member(db, "qc")
    application = make_application(make_applicant("QUORUM01"))

    committee_vote_service.cast_vote(db, application.id, a.id, CommitteeVoteChoice.ACCEPT)
    a.is_active = False
    db.flush()
    committee_vote_service.cast_vote(db, application.id, b.id, CommitteeVoteChoice.ACCEPT)

    # b is the only active member who voted; c hasn't — no outcome yet
    assert committee_vote_service.check_and_record_outcome(db, application.id, b.id) is None
    committee_vote_service.cast_vote(db, application.id, c.id, CommitteeVoteChoice.REJECT)
    decision = committee_vote_service.check_and_record_outcome(db, application.id, c.id)
    assert decision.decision_status == "Under Review"  # 1-1 tie between active members


# ── Account safeguards ─────────────────────────────────────────────────

def test_admin_cannot_deactivate_themselves(db, admin_user):
    import pytest
    with pytest.raises(ValueError):
        user_service.update_user(db, admin_user.id, {"is_active": False}, updated_by=admin_user.id)


def test_only_one_active_convener(db, admin_user):
    import pytest
    user_service.create_user(db, "c1@t", "c1", "pw123456", "C One", UserRole.CONVENER, admin_user.id)
    with pytest.raises(ValueError):
        user_service.create_user(db, "c2@t", "c2", "pw123456", "C Two", UserRole.CONVENER, admin_user.id)


# ── Lists, stats, filters ──────────────────────────────────────────────

def test_applicant_list_average_follows_the_criteria_course_list(db, program, admin_user, make_applicant, make_application, make_mark):
    _criteria(db, program, admin_user, courses=["CSC2001F", "CSC2002S", "CSC3002F"])
    applicant = make_applicant("LISTAVG1", source=ApplicantPathway.CSC05)
    make_application(applicant)
    for course, value in [("CSC2001F", 60.0), ("CSC2002S", 60.0), ("CSC3002F", 60.0), ("CSC3003S", 99.0)]:
        make_mark(applicant, value, course_id=course)

    [row] = applicant_service.list_applicants_for_program(db, program.id)

    assert row["average"] == 60.0  # CSC3003S is not in the course list


def test_stats_report_ready_to_register(db, program, admin_user, make_applicant, make_application):
    application = make_application(make_applicant("STATRTR1"))
    decision_service.record_decision(db, application.id, "Firm Offer", "convener_decision", None, admin_user.id)
    stats = stats_service.get_program_stats(db, program.id)
    assert stats["ready_to_register"] == 1
    assert "decision_pending" not in stats


def test_bad_filter_values_are_422_not_500(client):
    assert client.get("/api/audit/", params={"action_type": "bogus"}).status_code == 422
    assert client.get("/api/applicants/", params={"status": "bogus"}).status_code == 422


def test_program_patch_changes_only_what_is_sent(client, db, program):
    program.is_active = False
    db.flush()
    response = client.patch(f"/api/programs/{program.id}", json={"name": "CS Honours 2027"})
    assert response.status_code == 200
    assert response.json()["name"] == "CS Honours 2027"
    assert response.json()["is_active"] is False


def test_audit_log_is_stored_as_plain_values(db, admin_user, make_applicant, make_mark):
    applicant = make_applicant("AUDITV01")
    mark = make_mark(applicant, 70.0, status=MarkStatus.PENDING_VERIFICATION)
    mark_service.verify_mark(db, mark.id, MarkStatus.VERIFIED, verified_by=admin_user.id)
    log = db.query(AuditLog).filter_by(table_name="Mark", field_changed="status").one()
    assert (log.old_value, log.new_value) == ("pending_verification", "verified")


def test_full_profile_includes_marks_and_applications(client, db, make_applicant, make_application, make_mark):
    applicant = make_applicant("FULL0001")
    make_application(applicant)
    make_mark(applicant, 71.0)
    body = client.get(f"/api/applicants/{applicant.id}/full").json()
    assert body["marks"][0]["mark"] == 71.0
    assert body["applications"][0]["status"] == "applied"
