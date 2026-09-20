"""applications: store the faculty's (ASR) program action / status

Revision ID: b8d4f2a6c1e9
Revises: a7c3e1f5b8d2
Create Date: 2026-09-20

Each ASR import now records the faculty's Program Action and Program Status
for every CS honours application, so the system can flag where its own
decisions and the faculty's records disagree. Existing applications start
empty and are filled in by the next ASR import.
"""
from alembic import op
import sqlalchemy as sa


revision = 'b8d4f2a6c1e9'
down_revision = 'a7c3e1f5b8d2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('applications', sa.Column('asr_program_action', sa.String(), nullable=True))
    op.add_column('applications', sa.Column('asr_program_status', sa.String(), nullable=True))
    op.add_column('applications', sa.Column('asr_updated_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('applications', 'asr_updated_at')
    op.drop_column('applications', 'asr_program_status')
    op.drop_column('applications', 'asr_program_action')
