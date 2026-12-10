"""Enable PostgreSQL row-level security for tenant-owned records.

Revision ID: 0004_tenant_rls
Revises: 0003_tenant_scope
"""
from alembic import op

revision = "0004_tenant_rls"
down_revision = "0003_tenant_scope"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("cloud_services", "cloud_deployments", "cloud_audit_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tiger_tenant_isolation ON {table} "
            "USING (tenant_id = current_setting('app.tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
        )


def downgrade():
    for table in ("cloud_audit_events", "cloud_deployments", "cloud_services"):
        op.execute(f"DROP POLICY IF EXISTS tiger_tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
