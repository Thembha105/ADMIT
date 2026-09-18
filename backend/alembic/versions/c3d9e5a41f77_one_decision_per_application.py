"""one decision per application: collapse duplicate rows, enforce uniqueness

Revision ID: c3d9e5a41f77
Revises: b7f1c4a92d10
Create Date: 2026-09-18

An application used to accumulate a new AdmissionDecision row every time a
criteria change flipped its classification, so a single student could end up
with a dozen rows. Decisions are now kept as ONE row per application, updated
in place.

This migration does two things:
  1. Deletes the superseded rows, keeping the most recent decision for each
     application (newest decision_date, with the highest id breaking ties).
  2. Adds a unique constraint on application_id so a second row can never be
     inserted again — the services upsert now, and this is the backstop.

IRREVERSIBLE: the superseded rows are deleted, not archived. The transitions
they represented remain in audit_logs (each status change was logged with its
old and new value), but the decision rows themselves do not come back on
downgrade. Take a backup of admission_decisions first if you want them:

    CREATE TABLE admission_decisions_backup AS
    SELECT * FROM admission_decisions;
"""
from alembic import op
import sqlalchemy as sa


revision = 'c3d9e5a41f77'
down_revision = 'b2c3d4e5f6a7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Keep the newest decision per application. decision_date is the ordering
    # the application code treats as "latest"; id breaks ties, since rows
    # written in the same batch can share a timestamp.
    op.execute(sa.text("""
        DELETE FROM admission_decisions
        WHERE id NOT IN (
            SELECT DISTINCT ON (application_id) id
            FROM admission_decisions
            ORDER BY application_id, decision_date DESC, id DESC
        )
    """))

    op.create_unique_constraint(
        'uq_decision_per_application', 'admission_decisions', ['application_id']
    )


def downgrade() -> None:
    # Only the constraint can be undone. The deleted rows are gone for good —
    # see the note at the top of this file.
    op.drop_constraint('uq_decision_per_application', 'admission_decisions', type_='unique')
