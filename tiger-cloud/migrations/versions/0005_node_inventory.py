"""Create tenant-scoped cloud node inventory.

Revision ID: 0005_node_inventory
Revises: 0004_tenant_rls
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_node_inventory"
down_revision = "0004_tenant_rls"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cloud_nodes",
        sa.Column("node_id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("hostname", sa.String(255), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("cpu_cores", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("memory_mb", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("gpu_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("gpu_memory_mb", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("labels", sa.JSON(), nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_heartbeat", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_cloud_nodes_tenant_id", "cloud_nodes", ["tenant_id"])


def downgrade():
    op.drop_index("ix_cloud_nodes_tenant_id", table_name="cloud_nodes")
    op.drop_table("cloud_nodes")
