"""widen harmony text fields

Revision ID: aab6d9ff5630
Revises: 3aac7f0b80f5
Create Date: 2026-12-11 23:26:41.068464

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = 'aab6d9ff5630'
down_revision: Union[str, None] = '3aac7f0b80f5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("ai_interventions") as batch_op:
            batch_op.alter_column(
                "alternative_interpretation",
                existing_type=sa.String(length=128),
                type_=sa.Text(),
                existing_nullable=False,
            )
            batch_op.alter_column(
                "recommended_action",
                existing_type=sa.String(length=128),
                type_=sa.Text(),
                existing_nullable=False,
            )
        with op.batch_alter_table("agent_messages") as batch_op:
            batch_op.alter_column(
                "to_agent",
                existing_type=sa.String(length=64),
                type_=sa.Text(),
                existing_nullable=False,
            )
        return

    op.alter_column(
        "ai_interventions",
        "alternative_interpretation",
        existing_type=sa.String(length=128),
        type_=sa.Text(),
        existing_nullable=False,
    )

    op.alter_column(
        "ai_interventions",
        "recommended_action",
        existing_type=sa.String(length=128),
        type_=sa.Text(),
        existing_nullable=False,
    )

    op.alter_column(
        "agent_messages",
        "to_agent",
        existing_type=sa.String(length=64),
        type_=sa.Text(),
        existing_nullable=False,
    )

def downgrade() -> None:
    pass
