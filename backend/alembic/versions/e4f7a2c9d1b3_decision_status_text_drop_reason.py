"""decision_status holds ASR wording as text; drop decision_reason

Revision ID: e4f7a2c9d1b3
Revises: c3d9e5a41f77
Create Date: 2026-09-19

admission_decisions.decision_status changes from the decisionstatus enum to
free text holding the decision exactly as ASR receives it, e.g.
"Conditional Offer: Change application from CSC05 to CSC06".

Existing rows are converted to ASR wording:
    UNDER_REVIEW           -> Under Review
    CONDITIONALLY_ACCEPTED -> Conditional Offer
    ACCEPTED               -> Firm Offer
    REJECTED               -> Deny: Not competitive

decision_reason is dropped. Its contents are lost on upgrade.
"""
from alembic import op
import sqlalchemy as sa


revision = 'e4f7a2c9d1b3'
down_revision = 'c3d9e5a41f77'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("""
        ALTER TABLE admission_decisions
        ALTER COLUMN decision_status TYPE TEXT
        USING CASE decision_status::text
            WHEN 'UNDER_REVIEW' THEN 'Under Review'
            WHEN 'CONDITIONALLY_ACCEPTED' THEN 'Conditional Offer'
            WHEN 'ACCEPTED' THEN 'Firm Offer'
            WHEN 'REJECTED' THEN 'Deny: Not competitive'
            ELSE decision_status::text
        END
    """))
    op.execute(sa.text("DROP TYPE IF EXISTS decisionstatus"))
    op.drop_column('admission_decisions', 'decision_reason')


def downgrade() -> None:
    op.add_column('admission_decisions', sa.Column('decision_reason', sa.Text(), nullable=True))
    op.execute(sa.text(
        "CREATE TYPE decisionstatus AS ENUM "
        "('UNDER_REVIEW', 'CONDITIONALLY_ACCEPTED', 'ACCEPTED', 'REJECTED')"
    ))
    # Best effort: wording beyond the four base decisions collapses to its
    # category (anything else becomes UNDER_REVIEW).
    op.execute(sa.text("""
        ALTER TABLE admission_decisions
        ALTER COLUMN decision_status TYPE decisionstatus
        USING (CASE
            WHEN decision_status LIKE 'Firm Offer%' THEN 'ACCEPTED'
            WHEN decision_status LIKE 'Conditional Offer%' THEN 'CONDITIONALLY_ACCEPTED'
            WHEN decision_status LIKE 'Deny%' THEN 'REJECTED'
            ELSE 'UNDER_REVIEW'
        END)::decisionstatus
    """))
