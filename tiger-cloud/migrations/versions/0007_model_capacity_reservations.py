"""Add durable tenant-scoped model capacity reservations."""
from alembic import op
import sqlalchemy as sa

revision = "0007_model_capacity_reservations"
down_revision = "0006_model_host_registry"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cloud_model_reservations",
        sa.Column("reservation_id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("model_id", sa.String(128), nullable=False),
        sa.Column("node_id", sa.String(128), nullable=False),
        sa.Column("required_ram_mb", sa.Integer(), nullable=False),
        sa.Column("required_vram_mb", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("required_cpu_count", sa.Integer(), nullable=False),
        sa.Column("required_disk_gb", sa.Float(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_cloud_model_reservations_active_tenant_model", "cloud_model_reservations",
        ["tenant_id", "model_id"], unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )
    op.create_index("ix_cloud_model_reservations_tenant_id", "cloud_model_reservations", ["tenant_id"])
    op.create_index("ix_cloud_model_reservations_node_id", "cloud_model_reservations", ["node_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE cloud_model_reservations ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE cloud_model_reservations FORCE ROW LEVEL SECURITY")
        op.execute("""
            CREATE POLICY tenant_isolation ON cloud_model_reservations
            USING (tenant_id = current_setting('app.tenant_id', true))
            WITH CHECK (tenant_id = current_setting('app.tenant_id', true))
        """)


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON cloud_model_reservations")
        op.execute("ALTER TABLE cloud_model_reservations NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE cloud_model_reservations DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_cloud_model_reservations_node_id", table_name="cloud_model_reservations")
    op.drop_index("uq_cloud_model_reservations_active_tenant_model", table_name="cloud_model_reservations")
    op.drop_index("ix_cloud_model_reservations_tenant_id", table_name="cloud_model_reservations")
    op.drop_table("cloud_model_reservations")
