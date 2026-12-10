"""Add tenant ownership to service, deployment and audit records."""
from alembic import op
import sqlalchemy as sa

revision = "0002_tenant_scoping"
down_revision = "0001_control_plane_registry"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("cloud_services", "cloud_deployments", "cloud_audit_events"):
        op.add_column(table, sa.Column("tenant_id", sa.String(128), nullable=False, server_default="default"))
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])


def downgrade():
    for table in ("cloud_audit_events", "cloud_deployments", "cloud_services"):
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        op.drop_column(table, "tenant_id")
