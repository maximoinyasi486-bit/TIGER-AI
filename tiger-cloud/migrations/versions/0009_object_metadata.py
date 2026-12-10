"""Create tenant-scoped object metadata registry.

Revision ID: 0009_object_metadata
Revises: 0008_node_agent_credentials
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_object_metadata"
down_revision = "0008_node_agent_credentials"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cloud_objects",
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("object_name", sa.String(512), nullable=False),
        sa.Column("revision", sa.String(128), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("content_type", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "object_name", "revision", name="pk_cloud_objects"),
    )
    op.create_index("ix_cloud_objects_tenant_id", "cloud_objects", ["tenant_id"])


def downgrade():
    op.drop_index("ix_cloud_objects_tenant_id", table_name="cloud_objects")
    op.drop_table("cloud_objects")
