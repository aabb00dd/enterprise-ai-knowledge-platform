"""Track stored bytes and stale work for quotas and ingestion recovery."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("storage_bytes", sa.BigInteger(), nullable=True))
    op.add_column(
        "documents",
        sa.Column("job_touched_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_documents_stale_jobs",
        "documents",
        ["job_touched_at", "id"],
        postgresql_where=sa.text("status IN ('queued', 'processing', 'deleting')"),
    )


def downgrade() -> None:
    op.drop_index("ix_documents_stale_jobs", table_name="documents")
    op.drop_column("documents", "job_touched_at")
    op.drop_column("documents", "storage_bytes")
