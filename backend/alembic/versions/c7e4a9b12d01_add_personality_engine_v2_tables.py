"""add personality engine v2 tables

Revision ID: c7e4a9b12d01
Revises: aab6d9ff5630
Create Date: 2026-12-24 06:05:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "c7e4a9b12d01"
down_revision: Union[str, None] = "aab6d9ff5630"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "personality_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("dim_ei", sa.Float(), nullable=False, server_default="50.0"),
        sa.Column("dim_sn", sa.Float(), nullable=False, server_default="50.0"),
        sa.Column("dim_tf", sa.Float(), nullable=False, server_default="50.0"),
        sa.Column("dim_jp", sa.Float(), nullable=False, server_default="50.0"),
        sa.Column("baseline_confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("baseline_source", sa.String(length=32), nullable=False, server_default="unset"),
        sa.Column("baseline_type_label", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("assessment_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("assessment_answers_json", sa.JSON(), nullable=False),
        sa.Column("declared_prefs_json", sa.JSON(), nullable=False),
        sa.Column("personal_values_json", sa.JSON(), nullable=False),
        sa.Column("decision_tendencies_json", sa.JSON(), nullable=False),
        sa.Column("behavioral_scores_json", sa.JSON(), nullable=False),
        sa.Column("last_observation_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index("ix_personality_profiles_user_id", "personality_profiles", ["user_id"], unique=True)

    op.create_table(
        "behaviour_observations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("room_id", sa.String(length=36), nullable=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("source_message_id", sa.String(length=36), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="message"),
        sa.Column("signal_key", sa.String(length=64), nullable=False),
        sa.Column("evidence_value", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("alpha_applied", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("consent_snapshot", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("room_type", sa.String(length=24), nullable=False, server_default="sanctuary"),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_message_id"], ["messages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "source_message_id", "signal_key", name="uq_behaviour_obs_idempotent"),
    )
    op.create_index("ix_behaviour_observations_user_id", "behaviour_observations", ["user_id"])
    op.create_index("ix_behaviour_observations_room_id", "behaviour_observations", ["room_id"])
    op.create_index("ix_behaviour_observations_source_message_id", "behaviour_observations", ["source_message_id"])
    op.create_index("ix_behaviour_observations_signal_key", "behaviour_observations", ["signal_key"])
    op.create_index("ix_behaviour_observations_created_at", "behaviour_observations", ["created_at"])
    op.create_index("ix_behaviour_obs_user_created", "behaviour_observations", ["user_id", "created_at"])

    op.create_table(
        "conversation_states",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("current_intent", sa.String(length=120), nullable=False, server_default="communicate"),
        sa.Column("expressed_emotion", sa.String(length=64), nullable=False, server_default="neutral"),
        sa.Column("communication_tone", sa.String(length=64), nullable=False, server_default="neutral"),
        sa.Column("current_topic", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("anger", sa.Float(), nullable=False, server_default="10.0"),
        sa.Column("frustration", sa.Float(), nullable=False, server_default="15.0"),
        sa.Column("confusion", sa.Float(), nullable=False, server_default="15.0"),
        sa.Column("emotional_intensity", sa.Float(), nullable=False, server_default="20.0"),
        sa.Column("defensiveness", sa.Float(), nullable=False, server_default="15.0"),
        sa.Column("escalation_risk", sa.Float(), nullable=False, server_default="10.0"),
        sa.Column("advice_readiness", sa.Float(), nullable=False, server_default="55.0"),
        sa.Column("needs_hint", sa.String(length=32), nullable=False, server_default="observe"),
        sa.Column("turn_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_message_id", sa.String(length=36), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("conversation_id", "user_id", name="uq_conv_state_user"),
    )
    op.create_index("ix_conversation_states_conversation_id", "conversation_states", ["conversation_id"])
    op.create_index("ix_conversation_states_user_id", "conversation_states", ["user_id"])

    op.create_table(
        "personality_score_history",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("dimension_level", sa.String(length=24), nullable=False),
        sa.Column("dimension_key", sa.String(length=64), nullable=False),
        sa.Column("old_score", sa.Float(), nullable=False),
        sa.Column("new_score", sa.Float(), nullable=False),
        sa.Column("delta", sa.Float(), nullable=False),
        sa.Column("alpha", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("observation_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["observation_id"], ["behaviour_observations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_personality_score_history_user_id", "personality_score_history", ["user_id"])
    op.create_index("ix_personality_score_history_dimension_key", "personality_score_history", ["dimension_key"])
    op.create_index("ix_personality_score_history_created_at", "personality_score_history", ["created_at"])
    op.create_index("ix_personality_hist_user_ver", "personality_score_history", ["user_id", "profile_version"])


def downgrade() -> None:
    op.drop_index("ix_personality_hist_user_ver", table_name="personality_score_history")
    op.drop_index("ix_personality_score_history_created_at", table_name="personality_score_history")
    op.drop_index("ix_personality_score_history_dimension_key", table_name="personality_score_history")
    op.drop_index("ix_personality_score_history_user_id", table_name="personality_score_history")
    op.drop_table("personality_score_history")

    op.drop_index("ix_conversation_states_user_id", table_name="conversation_states")
    op.drop_index("ix_conversation_states_conversation_id", table_name="conversation_states")
    op.drop_table("conversation_states")

    op.drop_index("ix_behaviour_obs_user_created", table_name="behaviour_observations")
    op.drop_index("ix_behaviour_observations_created_at", table_name="behaviour_observations")
    op.drop_index("ix_behaviour_observations_signal_key", table_name="behaviour_observations")
    op.drop_index("ix_behaviour_observations_source_message_id", table_name="behaviour_observations")
    op.drop_index("ix_behaviour_observations_room_id", table_name="behaviour_observations")
    op.drop_index("ix_behaviour_observations_user_id", table_name="behaviour_observations")
    op.drop_table("behaviour_observations")

    op.drop_index("ix_personality_profiles_user_id", table_name="personality_profiles")
    op.drop_table("personality_profiles")
