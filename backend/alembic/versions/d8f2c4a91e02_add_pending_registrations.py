"""add pending_registrations staging table

Revision ID: d8f2c4a91e02
Revises: c7e4a9b12d01
Create Date: 2026-12-27 02:05:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "d8f2c4a91e02"
down_revision: Union[str, None] = "c7e4a9b12d01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pending_registrations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=True),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_admin_candidate", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("username"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_pending_registrations_email", "pending_registrations", ["email"], unique=True)
    op.create_index("ix_pending_registrations_username", "pending_registrations", ["username"], unique=True)
    op.create_index("ix_pending_registrations_token_hash", "pending_registrations", ["token_hash"], unique=True)
    op.create_index("ix_pending_registrations_expires_at", "pending_registrations", ["expires_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_pending_registrations_expires_at", table_name="pending_registrations")
    op.drop_index("ix_pending_registrations_token_hash", table_name="pending_registrations")
    op.drop_index("ix_pending_registrations_username", table_name="pending_registrations")
    op.drop_index("ix_pending_registrations_email", table_name="pending_registrations")
    op.drop_table("pending_registrations")
