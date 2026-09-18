"""committee votes table

Adds committee_votes — structured, per-member accept/reject votes, one row
per (application, voter). Resolves a real gap: the frontend has always
modelled three structured per-member votes (ApplicantDetails.tsx), but the
backend only ever stored a free-text summary on AdmissionDecision
(decision_reason). Themba's team decided votes need to be individually
queryable for accountability.

This is purely additive — no existing table changes, no data migration
needed, since nothing currently records structured votes anywhere.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-09-17
"""
from alembic import op
import sqlalchemy as sa


revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "committee_votes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("voter_id", sa.Integer(), nullable=False),
        sa.Column(
            "vote",
            sa.Enum("ACCEPT", "REJECT", name="committeevotechoice"),
            nullable=False,
        ),
        sa.Column("voted_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["voter_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "application_id", "voter_id", name="uq_vote_per_member_per_application",
        ),
    )
    op.create_index(op.f("ix_committee_votes_id"), "committee_votes", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_committee_votes_id"), table_name="committee_votes")
    op.drop_table("committee_votes")
    # The enum type is dropped automatically with the table on most
    # PostgreSQL/Alembic setups; if a stale "committeevotechoice" type
    # causes a conflict on a future upgrade, drop it manually:
    # op.execute("DROP TYPE IF EXISTS committeevotechoice")