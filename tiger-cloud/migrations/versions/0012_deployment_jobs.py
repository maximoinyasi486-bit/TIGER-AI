"""Add tenant-scoped durable deployment job queue."""
from alembic import op
import sqlalchemy as sa

revision = "0012_deployment_jobs"
down_revision = "0011_storage_usage_bigint"
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint(
        "uq_cloud_deployments_id_tenant", "cloud_deployments", ["deployment_id", "tenant_id"],
    )
    op.create_table(
        "cloud_deployment_jobs",
        sa.Column("job_id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("deployment_id", sa.String(128), nullable=False),
        sa.Column("state", sa.String(24), nullable=False, server_default="queued"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("lease_owner", sa.String(128)),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("attempt_count >= 0", name="ck_cloud_deployment_jobs_attempts_nonnegative"),
        sa.CheckConstraint("max_attempts BETWEEN 1 AND 10", name="ck_cloud_deployment_jobs_max_attempts"),
        sa.CheckConstraint(
            "state IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_cloud_deployment_jobs_state",
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id", "tenant_id"],
            ["cloud_deployments.deployment_id", "cloud_deployments.tenant_id"],
            ondelete="RESTRICT",
            name="fk_cloud_deployment_jobs_deployment_tenant",
        ),
    )
    op.create_index(
        "ix_cloud_deployment_jobs_claim",
        "cloud_deployment_jobs",
        ["tenant_id", "state", "created_at"],
    )
    op.create_index(
        "ix_cloud_deployment_jobs_lease",
        "cloud_deployment_jobs",
        ["state", "lease_expires_at"],
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE cloud_deployment_jobs ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE cloud_deployment_jobs FORCE ROW LEVEL SECURITY")
        op.execute("""
            CREATE POLICY cloud_deployment_jobs_tenant_policy ON cloud_deployment_jobs
            USING (tenant_id = current_setting('app.tenant_id', true))
            WITH CHECK (tenant_id = current_setting('app.tenant_id', true))
        """)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS cloud_deployment_jobs_tenant_policy ON cloud_deployment_jobs")
    op.drop_index("ix_cloud_deployment_jobs_lease", table_name="cloud_deployment_jobs")
    op.drop_index("ix_cloud_deployment_jobs_claim", table_name="cloud_deployment_jobs")
    op.drop_table("cloud_deployment_jobs")
    op.drop_constraint("uq_cloud_deployments_id_tenant", "cloud_deployments", type_="unique")
