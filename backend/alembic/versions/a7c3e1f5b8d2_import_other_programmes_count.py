"""import batches: count ASR rows for other programmes

Revision ID: a7c3e1f5b8d2
Revises: f1a8c6d2e9b4
Create Date: 2026-09-20

ASR imports now ignore rows that aren't CS honours (Academic Plan without
CSC05/CSC06). This column records how many were ignored per import, so the
import page can show it.
"""
from alembic import op
import sqlalchemy as sa


revision = 'a7c3e1f5b8d2'
down_revision = 'f1a8c6d2e9b4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'import_batches',
        sa.Column('rows_not_cs_honours', sa.Integer(), nullable=False, server_default='0'),
    )


def downgrade() -> None:
    op.drop_column('import_batches', 'rows_not_cs_honours')
