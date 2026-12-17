"""add joining and annual fee columns to cards

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-17 10:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cards', sa.Column('joining_fee_inr', sa.Numeric(precision=12, scale=2), nullable=True))
    op.add_column('cards', sa.Column('annual_fee_inr', sa.Numeric(precision=12, scale=2), nullable=True))


def downgrade() -> None:
    op.drop_column('cards', 'annual_fee_inr')
    op.drop_column('cards', 'joining_fee_inr')
