"""Add tenant ownership and append-only audit protection."""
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

    # PostgreSQL-level guard: even accidental UPDATE/DELETE statements from the
    # application role cannot rewrite or erase audit history.
    op.execute("""
        CREATE OR REPLACE FUNCTION tiger_cloud_reject_audit_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'cloud audit events are append-only';
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER trg_cloud_audit_append_only
        BEFORE UPDATE OR DELETE ON cloud_audit_events
        FOR EACH ROW EXECUTE FUNCTION tiger_cloud_reject_audit_mutation()
    """)


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS trg_cloud_audit_append_only ON cloud_audit_events")
    op.execute("DROP FUNCTION IF EXISTS tiger_cloud_reject_audit_mutation()")
    for table in ("cloud_audit_events", "cloud_deployments", "cloud_services"):
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        op.drop_column(table, "tenant_id")
