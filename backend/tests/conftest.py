"""
tests/conftest.py

Shared pytest fixtures for the ADMIT backend test suite.

KEY DESIGN DECISION — tests run against an in-memory SQLite database, not
the real Supabase one. Three reasons:

1. Isolation. The team shares one Supabase database. A test suite that
   wrote to it would corrupt everyone else's data every time it ran.
2. Speed. Supabase round-trips are ~200ms (measured — see
   MANUAL_TESTING_LOG.md Test 12). In-memory SQLite is effectively instant,
   so a full suite runs in seconds rather than minutes.
3. Repeatability. Every test starts from a known-empty database, so tests
   can't pass or fail depending on what data happens to be sitting there.

The tradeoff: SQLite is not PostgreSQL. It's more permissive about some
constraints, so a test passing here doesn't *guarantee* the same behaviour
in production. For the logic being tested (parsing, ranking, permissions)
that gap doesn't matter — those are pure Python. Anything genuinely
Postgres-specific should be verified manually against the real database and
recorded in MANUAL_TESTING_LOG.md instead.
"""

import os
import pytest

# The app reads these at import time and raises RuntimeError if SECRET_KEY is
# missing, so they must be set BEFORE any app module is imported below.
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-used-in-production")
os.environ.setdefault("ACCESS_TOKEN_EXPIRE_HOURS", "8")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (
    User, UserRole, Program, Applicant, ApplicantPathway,
    Application, ApplicationStatus, Mark, MarkSource, MarkStatus,
    Criteria,
)


@pytest.fixture
def db():
    """
    A fresh, empty database for a single test.

    StaticPool + a shared in-memory connection is required here: by default
    each SQLite connection gets its OWN separate in-memory database, so
    tables created on one connection would be invisible to the next. This
    keeps every session in a test pointed at the same one.

    The database is destroyed when the test ends, so no state leaks between
    tests.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine)
    session = TestSession()

    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def admin_user(db):
    """An active admin — the role with every permission."""
    user = User(
        email="admin@test.local",
        username="test_admin",
        hashed_password="not-a-real-hash",  # no test here logs in for real
        full_name="Test Admin",
        role=UserRole.ADMIN,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def program(db):
    """
    A programme. Almost every other entity hangs off one of these —
    applications, criteria, and imports are all scoped by program_id.
    """
    p = Program(name="CS Honours", code="CSC3003S", is_active=True)
    db.add(p)
    db.flush()
    return p


@pytest.fixture
def make_applicant(db):
    """
    Factory for applicants. Returned as a function rather than a single
    fixture because most tests need several applicants with different
    pathways or marks, and a plain fixture can only produce one.
    """
    def _make(student_number: str, source=ApplicantPathway.CSC05, **kwargs):
        applicant = Applicant(
            student_number=student_number,
            first_name=kwargs.get("first_name", "Test"),
            last_name=kwargs.get("last_name", "Applicant"),
            email=kwargs.get("email"),
            source=source,
            institution=kwargs.get("institution"),
        )
        db.add(applicant)
        db.flush()
        return applicant
    return _make


@pytest.fixture
def make_mark(db):
    """
    Factory for marks. `status` defaults to VERIFIED because most tests care
    about marks that actually count toward an average — imports create marks
    as PENDING_VERIFICATION, and those are deliberately excluded from every
    calculation, so a test using the default would otherwise silently
    measure nothing.
    """
    def _make(applicant, mark_value: float, course_id="CSC2001F",
              source=MarkSource.UCT, status=MarkStatus.VERIFIED,
              equivalency_adjustment=1.0):
        m = Mark(
            applicant_id=applicant.id,
            source=source,
            mark=mark_value,
            course_id=course_id,
            verified=(status == MarkStatus.VERIFIED),
            status=status,
            equivalency_adjustment=equivalency_adjustment,
        )
        db.add(m)
        db.flush()
        return m
    return _make


@pytest.fixture
def make_application(db, program):
    """Factory linking an applicant to the test programme."""
    def _make(applicant, status=ApplicationStatus.APPLIED):
        app = Application(
            applicant_id=applicant.id,
            program_id=program.id,
            status=status,
            is_late=False,
        )
        db.add(app)
        db.flush()
        return app
    return _make


@pytest.fixture
def criteria(db, program, admin_user):
    """
    Admission thresholds for the test programme. Accept at 70, reject below
    55 — leaving 55-70 as the borderline/committee-review band, which is the
    range most ranking tests need to exercise.
    """
    c = Criteria(
        program_id=program.id,
        threshold_accept=70.0,
        threshold_reject=55.0,
        weighting_rules=None,
        set_by_id=admin_user.id,
    )
    db.add(c)
    db.flush()
    return c