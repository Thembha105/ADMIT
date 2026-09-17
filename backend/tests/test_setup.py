"""
Sanity check that the test infrastructure itself works, before any real
tests depend on it. If these fail, nothing else in the suite is meaningful.
"""

from app.models import ApplicantPathway, MarkStatus


def test_database_fixture_is_empty(db):
    """Each test must start from a clean database."""
    from app.models import Applicant
    assert db.query(Applicant).count() == 0


def test_fixtures_create_linked_records(db, program, make_applicant, make_application):
    """The factory fixtures should produce properly linked rows."""
    applicant = make_applicant("TESTAPP001", source=ApplicantPathway.CSC05)
    application = make_application(applicant)

    assert applicant.id is not None
    assert application.applicant_id == applicant.id
    assert application.program_id == program.id


def test_isolation_between_tests(db, make_applicant):
    """
    Creates an applicant with the SAME student number as the test above.
    If the database weren't reset between tests, the unique constraint on
    student_number would make this fail — so this passing proves isolation.
    """
    applicant = make_applicant("TESTAPP001")
    assert applicant.student_number == "TESTAPP001"


def test_mark_fixture_defaults_to_verified(db, make_applicant, make_mark):
    """
    Marks default to VERIFIED in the fixture — see conftest for why.
    Worth asserting explicitly so a future change to that default doesn't
    silently break every average-calculation test.
    """
    applicant = make_applicant("TESTAPP002")
    mark = make_mark(applicant, 75.0)

    assert mark.status == MarkStatus.VERIFIED
    assert mark.verified is True