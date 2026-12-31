"""Persist assistant provenance and index conversation lookups."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("answer_mode", sa.String(16), nullable=True))
    op.add_column("messages", sa.Column("generation_status", sa.String(16), nullable=True))
    op.create_index("ix_messages_conversation_created", "messages", ["conversation_id", "created_at", "id"])
    op.create_index(
        "ix_conversations_membership_created", "conversations", ["tenant", "subject", "created_at", "id"]
    )


def downgrade() -> None:
    op.drop_index("ix_conversations_membership_created", table_name="conversations")
    op.drop_index("ix_messages_conversation_created", table_name="messages")
    op.drop_column("messages", "generation_status")
    op.drop_column("messages", "answer_mode")
