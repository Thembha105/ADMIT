"""applicant lifecycle: add ready_to_register status, backfill statuses

Revision ID: f1a8c6d2e9b4
Revises: e4f7a2c9d1b3
Create Date: 2026-09-20

Adds READY_TO_REGISTER to the applicationstatus enum and sets every existing
application's status from its votes and latest decision:
    convener's Firm Offer decision                   -> READY_TO_REGISTER
    any committee vote, or a convener/committee
    decision                                         -> REVIEWED
    everything else                                  -> APPLIED
Every status change made by the app after this is audit-logged; this one-off
backfill is not.
"""
from alembic import op
import sqlalchemy as sa


revision = 'f1a8c6d2e9b4'
down_revision = 'e4f7a2c9d1b3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A new enum value must be committed before it can be used.
    with op.get_context().autocommit_block():
        op.execute(sa.text("ALTER TYPE applicationstatus ADD VALUE IF NOT EXISTS 'READY_TO_REGISTER'"))

    op.execute(sa.text("""
        UPDATE applications a
        SET status = (CASE
            WHEN EXISTS (
                SELECT 1 FROM admission_decisions d
                WHERE d.application_id = a.id AND d.decision_status ILIKE 'firm offer%'
                  AND d.decision_type = 'convener_decision'
            ) THEN 'READY_TO_REGISTER'
            WHEN EXISTS (SELECT 1 FROM committee_votes v WHERE v.application_id = a.id)
              OR EXISTS (
                SELECT 1 FROM admission_decisions d
                WHERE d.application_id = a.id
                  AND d.decision_type IN ('convener_decision', 'committee_vote')
            ) THEN 'REVIEWED'
            ELSE 'APPLIED'
        END)::applicationstatus
    """))


def downgrade() -> None:
    # Postgres can't drop an enum value; move those rows back to REVIEWED.
    op.execute(sa.text(
        "UPDATE applications SET status = 'REVIEWED' WHERE status = 'READY_TO_REGISTER'"
    ))
