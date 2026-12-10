"""Add tenant-scoped durable object storage usage counters."""
from alembic import op
import sqlalchemy as sa

revision = "0010_tenant_storage_usage"
down_revision = "0009_global_model_host_node_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cloud_storage_usage",
        sa.Column("tenant_id", sa.String(128), primary_key=True),
        sa.Column("used_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("used_bytes >= 0", name="ck_cloud_storage_usage_nonnegative"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE cloud_storage_usage ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE cloud_storage_usage FORCE ROW LEVEL SECURITY")
        op.execute("""
            CREATE POLICY tenant_isolation ON cloud_storage_usage
            USING (tenant_id = current_setting('app.tenant_id', true))
            WITH CHECK (tenant_id = current_setting('app.tenant_id', true))
        """)


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON cloud_storage_usage")
        op.execute("ALTER TABLE cloud_storage_usage NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE cloud_storage_usage DISABLE ROW LEVEL SECURITY")
    op.drop_table("cloud_storage_usage")
