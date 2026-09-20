"""applications: store the faculty's (ASR) program reason

Revision ID: c2e6a9d4f7b1
Revises: b8d4f2a6c1e9
Create Date: 2026-09-20

The real ASR files show the Program Reason is needed to read some actions
correctly — e.g. DEIN (offer accepted) with reason NDPC was a conditional
offer, with NDPF a firm one. Filled in by the next ASR import.
"""
from alembic import op
import sqlalchemy as sa


revision = 'c2e6a9d4f7b1'
down_revision = 'b8d4f2a6c1e9'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('applications', sa.Column('asr_program_reason', sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column('applications', 'asr_program_reason')
