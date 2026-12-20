"""add hidden_fee_analyses table

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20 22:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'hidden_fee_analyses',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('description', sa.String(length=250), nullable=False),
        sa.Column('bank_name', sa.String(length=120), nullable=False),
        sa.Column('card_type', sa.String(length=10), nullable=False),
        sa.Column('foreign_currency', sa.String(length=3), nullable=False),
        sa.Column('foreign_amount', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('transaction_date', sa.Date(), nullable=False),
        sa.Column('reference_exchange_rate', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('reference_rate_source', sa.String(length=40), nullable=False),
        sa.Column('reference_rate_date', sa.Date(), nullable=True),
        sa.Column('bank_exchange_rate', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('actual_inr_debit', sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column('reported_foreign_tx_fee_inr', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('reported_gst_inr', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('reported_other_charges_inr', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('fees_included_in_bank_rate', sa.Boolean(), nullable=False),
        sa.Column('reference_inr_amount', sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column('exchange_rate_diff_inr', sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column('identifiable_charges_inr', sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column('unexplained_difference_inr', sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column('total_additional_cost_inr', sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column('effective_exchange_rate', sa.Numeric(precision=20, scale=6), nullable=False),
        sa.Column('analysis_status', sa.String(length=30), nullable=False),
        sa.Column('calculated_charges', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("card_type in ('debit','credit')", name='ck_hfa_card_type'),
        sa.CheckConstraint('foreign_amount > 0', name='ck_hfa_foreign_amount'),
        sa.CheckConstraint('actual_inr_debit > 0', name='ck_hfa_actual_debit'),
        sa.CheckConstraint(
            "analysis_status in ('complete','partial','unverified_difference','incomplete_data')",
            name='ck_hfa_status',
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_hidden_fee_analyses_created_at'), 'hidden_fee_analyses', ['created_at'], unique=False)
    op.create_index(op.f('ix_hidden_fee_analyses_user_id'), 'hidden_fee_analyses', ['user_id'], unique=False)
    op.create_index('ix_hfa_user_date', 'hidden_fee_analyses', ['user_id', 'transaction_date'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_hfa_user_date', table_name='hidden_fee_analyses')
    op.drop_index(op.f('ix_hidden_fee_analyses_user_id'), table_name='hidden_fee_analyses')
    op.drop_index(op.f('ix_hidden_fee_analyses_created_at'), table_name='hidden_fee_analyses')
    op.drop_table('hidden_fee_analyses')
