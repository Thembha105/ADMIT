"""criteria per pathway

Splits Criteria from one row per programme into one row per (programme,
pathway), so CSC05 (internal) and CSC06 (external/IT) applicants can be held
to genuinely different admission standards.

Backed by the client brief, which states admissions criteria "vary by
applicant institution and programme". Previously Criteria had a unique
constraint on program_id alone, so there was physically nowhere to store two
threshold sets — which is why the Criteria page's two-section CSC05/CSC06
layout had nothing to save to.

Existing rows are DUPLICATED rather than assigned a single pathway: each
existing criteria row becomes two rows with identical thresholds (one CSC05,
one CSC06), which a convener then edits independently. This preserves current
behaviour exactly at the moment of migration — every applicant is still judged
against the same numbers as before — while making the pathway split
expressible going forward.

Revision ID: a1b2c3d4e5f6
Revises: 60ca42b8360f
Create Date: 2026-09-17
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "a1b2c3d4e5f6"
down_revision = "60ca42b8360f"
branch_labels = None
depends_on = None


# The applicantpathway enum type already exists in the database — it was
# created with the applicants table in the initial migration. create_type=False
# tells Alembic to REFERENCE the existing type rather than trying to CREATE it
# again, which would fail with "type applicantpathway already exists".
applicant_pathway = postgresql.ENUM(
    "CSC05", "CSC06", name="applicantpathway", create_type=False,
)


def upgrade() -> None:
    # STEP 1 — add the column as NULLABLE.
    # It cannot be NOT NULL yet: existing rows have no value, and Postgres
    # would reject the column addition outright.
    op.add_column("criteria", sa.Column("source", applicant_pathway, nullable=True))

    # STEP 2 — drop the old constraint BEFORE duplicating rows.
    # The duplicate would violate uq_criteria_per_program (two rows, same
    # program_id), so the constraint has to go first.
    op.drop_constraint("uq_criteria_per_program", "criteria", type_="unique")

    # STEP 3 — duplicate every existing criteria row.
    # Note the enum values are written UPPERCASE ('CSC05', not 'csc05').
    # SQLAlchemy persists Python enums by member NAME, not .value — confirmed
    # against the initial migration, which declares the type as
    # sa.Enum('CSC05', 'CSC06', ...). Lowercase would fail the enum check.
    op.execute("UPDATE criteria SET source = 'CSC05' WHERE source IS NULL")

    op.execute("""
        INSERT INTO criteria (
            program_id, threshold_accept, threshold_reject, weighting_rules,
            set_by_id, created_at, updated_at, source
        )
        SELECT
            program_id, threshold_accept, threshold_reject, weighting_rules,
            set_by_id, created_at, updated_at, 'CSC06'
        FROM criteria
        WHERE source = 'CSC05'
    """)

    # STEP 4 — now every row has a pathway, so the column can be locked down.
    op.alter_column("criteria", "source", nullable=False)

    # STEP 5 — the new constraint: one criteria row per (programme, pathway).
    op.create_unique_constraint(
        "uq_criteria_per_program_source", "criteria", ["program_id", "source"],
    )


def downgrade() -> None:
    """
    Reverses the split. NOTE: this is LOSSY by nature — if a convener has set
    genuinely different CSC05 and CSC06 thresholds, collapsing back to one row
    per programme must discard one of them. The CSC05 row is kept and the
    CSC06 row deleted, matching which pathway the upgrade treated as the
    original. Any CSC06-specific threshold values are lost.
    """
    op.drop_constraint("uq_criteria_per_program_source", "criteria", type_="unique")

    op.execute("DELETE FROM criteria WHERE source = 'CSC06'")

    op.create_unique_constraint("uq_criteria_per_program", "criteria", ["program_id"])
    op.drop_column("criteria", "source")