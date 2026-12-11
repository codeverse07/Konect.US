"""add_root_admin_and_admin_invites

Revision ID: a94f4ed30649
Revises: 62f04cab8f5b
Create Date: 2026-12-11 19:19:57.152263

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = 'a94f4ed30649'
down_revision: Union[str, None] = '62f04cab8f5b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("is_root_admin", sa.Boolean(), nullable=False, server_default=sa.false()))
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "admin_invites" not in insp.get_table_names():
        op.create_table(
            "admin_invites",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("invited_by_admin_id", sa.String(length=36), nullable=True),
            sa.Column("candidate_user_id", sa.String(length=36), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("approved_by_admin_id", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["invited_by_admin_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["candidate_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["approved_by_admin_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_admin_invites_email", "admin_invites", ["email"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_admin_invites_email", table_name="admin_invites")
    op.drop_table("admin_invites")
    op.drop_column("users", "is_root_admin")
