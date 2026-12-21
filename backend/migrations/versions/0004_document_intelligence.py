"""add uploaded_documents and extracted_transactions tables

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21 20:15:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'uploaded_documents',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('original_filename', sa.String(length=255), nullable=False),
        sa.Column('file_type', sa.String(length=20), nullable=False),
        sa.Column('mime_type', sa.String(length=100), nullable=False),
        sa.Column('file_size_bytes', sa.Integer(), nullable=False),
        sa.Column('sha256_hash', sa.String(length=64), nullable=False),
        sa.Column('storage_key', sa.String(length=255), nullable=False),
        sa.Column('processing_status', sa.String(length=30), nullable=False),
        sa.Column('stage_history', sa.JSON(), nullable=False),
        sa.Column('extraction_method', sa.String(length=30), nullable=True),
        sa.Column('csv_columns', sa.JSON(), nullable=True),
        sa.Column('extracted_data', sa.JSON(), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('uploaded_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('extracted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("file_type in ('pdf','jpg','png','csv')", name='ck_doc_file_type'),
        sa.CheckConstraint('file_size_bytes > 0', name='ck_doc_size_pos'),
        sa.CheckConstraint(
            "processing_status in ('uploaded','validating','extracting_text','extracting_transactions',"
            "'validating_data','awaiting_review','confirmed','failed')",
            name='ck_doc_proc_status',
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('storage_key'),
    )
    op.create_index(op.f('ix_uploaded_documents_sha256_hash'), 'uploaded_documents', ['sha256_hash'], unique=False)
    op.create_index(op.f('ix_uploaded_documents_uploaded_at'), 'uploaded_documents', ['uploaded_at'], unique=False)
    op.create_index(op.f('ix_uploaded_documents_user_id'), 'uploaded_documents', ['user_id'], unique=False)
    op.create_index('ix_doc_user_uploaded', 'uploaded_documents', ['user_id', 'uploaded_at'], unique=False)

    op.create_table(
        'extracted_transactions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('row_index', sa.Integer(), nullable=False),
        sa.Column('description', sa.String(length=250), nullable=True),
        sa.Column('transaction_date', sa.Date(), nullable=True),
        sa.Column('bank_name', sa.String(length=120), nullable=True),
        sa.Column('card_type', sa.String(length=10), nullable=True),
        sa.Column('foreign_currency', sa.String(length=3), nullable=True),
        sa.Column('foreign_amount', sa.Numeric(precision=20, scale=4), nullable=True),
        sa.Column('actual_inr_debit', sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column('bank_exchange_rate', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('reference_exchange_rate', sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column('foreign_tx_fee_inr', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('gst_inr', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('other_charges_inr', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('fees_included_in_bank_rate', sa.Boolean(), nullable=False),
        sa.Column('field_metadata', sa.JSON(), nullable=False),
        sa.Column('overall_status', sa.String(length=20), nullable=False),
        sa.Column('validation_warnings', sa.JSON(), nullable=False),
        sa.Column('is_duplicate', sa.Boolean(), nullable=False),
        sa.Column('duplicate_of_id', sa.Integer(), nullable=True),
        sa.Column('user_corrections', sa.JSON(), nullable=True),
        sa.Column('user_confirmed_data', sa.JSON(), nullable=True),
        sa.Column('is_confirmed', sa.Boolean(), nullable=False),
        sa.Column('linked_analysis_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("card_type is null or card_type in ('debit','credit')", name='ck_ext_card_type'),
        sa.CheckConstraint(
            "overall_status in ('high_confidence','needs_review','missing','invalid')",
            name='ck_ext_overall_status',
        ),
        sa.ForeignKeyConstraint(['document_id'], ['uploaded_documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['linked_analysis_id'], ['hidden_fee_analyses.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_extracted_transactions_document_id'), 'extracted_transactions', ['document_id'], unique=False)
    op.create_index(op.f('ix_extracted_transactions_linked_analysis_id'), 'extracted_transactions', ['linked_analysis_id'], unique=False)
    op.create_index(op.f('ix_extracted_transactions_user_id'), 'extracted_transactions', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_extracted_transactions_user_id'), table_name='extracted_transactions')
    op.drop_index(op.f('ix_extracted_transactions_linked_analysis_id'), table_name='extracted_transactions')
    op.drop_index(op.f('ix_extracted_transactions_document_id'), table_name='extracted_transactions')
    op.drop_table('extracted_transactions')
    op.drop_index('ix_doc_user_uploaded', table_name='uploaded_documents')
    op.drop_index(op.f('ix_uploaded_documents_user_id'), table_name='uploaded_documents')
    op.drop_index(op.f('ix_uploaded_documents_uploaded_at'), table_name='uploaded_documents')
    op.drop_index(op.f('ix_uploaded_documents_sha256_hash'), table_name='uploaded_documents')
    op.drop_table('uploaded_documents')
