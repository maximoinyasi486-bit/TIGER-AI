"""Add tenant ownership to control-plane records and backfill legacy rows.

Revision ID: 0003_tenant_scope
Revises: 0002_service_heartbeat
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_tenant_scope"
down_revision = "0002_service_heartbeat"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("cloud_services", "cloud_deployments", "cloud_audit_events"):
        op.add_column(table, sa.Column("tenant_id", sa.String(128), nullable=True))
        op.execute(sa.text(f"UPDATE {table} SET tenant_id = 'default' WHERE tenant_id IS NULL"))
        op.alter_column(table, "tenant_id", existing_type=sa.String(128), nullable=False)
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])


def downgrade():
    for table in ("cloud_audit_events", "cloud_deployments", "cloud_services"):
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        op.drop_column(table, "tenant_id")
