"""Add tenant-isolated persistent model host registry."""
from alembic import op
import sqlalchemy as sa

revision = "0006_model_host_registry"
down_revision = "0005_tenant_model_public_ids"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cloud_model_hosts",
        sa.Column("host_id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("node_id", sa.String(128), nullable=False),
        sa.Column("credential_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("capacity_report", sa.JSON(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "node_id", name="uq_cloud_model_hosts_tenant_node"),
        sa.UniqueConstraint("credential_hash", name="uq_cloud_model_hosts_credential_hash"),
    )
    op.create_index("ix_cloud_model_hosts_tenant_id", "cloud_model_hosts", ["tenant_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE cloud_model_hosts ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE cloud_model_hosts FORCE ROW LEVEL SECURITY")
        op.execute("""
            CREATE POLICY tenant_isolation ON cloud_model_hosts
            USING (tenant_id = current_setting('app.tenant_id', true))
            WITH CHECK (tenant_id = current_setting('app.tenant_id', true))
        """)


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON cloud_model_hosts")
        op.execute("ALTER TABLE cloud_model_hosts NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE cloud_model_hosts DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_cloud_model_hosts_tenant_id", table_name="cloud_model_hosts")
    op.drop_table("cloud_model_hosts")
