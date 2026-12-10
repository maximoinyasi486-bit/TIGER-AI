"""Add tenant-owned workspace, task, event, checkpoint, approval and model metadata."""
from alembic import op
import sqlalchemy as sa

revision = "0004_tenant_workspaces_tasks_models"
down_revision = "0003_tenant_row_level_security"
branch_labels = None
depends_on = None

_TABLES = (
    "cloud_users",
    "cloud_workspaces",
    "cloud_tasks",
    "cloud_task_events",
    "cloud_checkpoints",
    "cloud_approvals",
    "cloud_models",
)


def upgrade():
    # Revision IDs have grown beyond Alembic's default VARCHAR(32).
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column(
            "alembic_version", "version_num",
            existing_type=sa.String(length=32), type_=sa.String(length=128),
            existing_nullable=False,
        )
    else:
        with op.batch_alter_table("alembic_version") as batch_op:
            batch_op.alter_column(
                "version_num", existing_type=sa.String(length=32),
                type_=sa.String(length=128), existing_nullable=False,
            )
    op.create_table(
        "cloud_users",
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("external_subject", sa.String(256), nullable=False),
        sa.Column("email", sa.String(320)),
        sa.Column("display_name", sa.String(128)),
        sa.Column("role", sa.String(32), nullable=False, server_default="member"),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "tenant_id", name="uq_cloud_users_id_tenant"),
        sa.UniqueConstraint("tenant_id", "external_subject", name="uq_cloud_users_tenant_subject"),
        sa.UniqueConstraint("tenant_id", "email", name="uq_cloud_users_tenant_email"),
    )
    op.create_index("ix_cloud_users_tenant_id", "cloud_users", ["tenant_id"])

    op.create_table(
        "cloud_workspaces",
        sa.Column("workspace_id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("labels", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "tenant_id", name="uq_cloud_workspaces_id_tenant"),
    )
    op.create_index("ix_cloud_workspaces_tenant_id", "cloud_workspaces", ["tenant_id"])

    op.create_table(
        "cloud_tasks",
        sa.Column("task_id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("workspace_id", sa.String(128), nullable=False),
        sa.Column("task_type", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("input_data", sa.JSON(), nullable=False),
        sa.Column("output_data", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("task_id", "tenant_id", name="uq_cloud_tasks_id_tenant"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "tenant_id"],
            ["cloud_workspaces.workspace_id", "cloud_workspaces.tenant_id"],
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_cloud_tasks_tenant_id", "cloud_tasks", ["tenant_id"])
    op.create_index("ix_cloud_tasks_workspace_id", "cloud_tasks", ["workspace_id"])

    op.create_table(
        "cloud_task_events",
        sa.Column("event_id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("task_id", sa.String(128), nullable=False),
        sa.Column("event_type", sa.String(128), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["cloud_tasks.task_id", "cloud_tasks.tenant_id"],
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_cloud_task_events_tenant_id", "cloud_task_events", ["tenant_id"])
    op.create_index("ix_cloud_task_events_task_id", "cloud_task_events", ["task_id"])

    op.create_table(
        "cloud_checkpoints",
        sa.Column("checkpoint_id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("task_id", sa.String(128), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("task_id", "sequence", name="uq_cloud_checkpoints_task_sequence"),
        sa.ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["cloud_tasks.task_id", "cloud_tasks.tenant_id"],
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_cloud_checkpoints_tenant_id", "cloud_checkpoints", ["tenant_id"])
    op.create_index("ix_cloud_checkpoints_task_id", "cloud_checkpoints", ["task_id"])

    op.create_table(
        "cloud_approvals",
        sa.Column("approval_id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("task_id", sa.String(128), nullable=False),
        sa.Column("action", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("request_data", sa.JSON(), nullable=False),
        sa.Column("decided_by", sa.String(128)),
        sa.Column("decision_note", sa.String(2048)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["cloud_tasks.task_id", "cloud_tasks.tenant_id"],
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_cloud_approvals_tenant_id", "cloud_approvals", ["tenant_id"])
    op.create_index("ix_cloud_approvals_task_id", "cloud_approvals", ["task_id"])

    op.create_table(
        "cloud_models",
        sa.Column("model_id", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(128), nullable=False),
        sa.Column("model_name", sa.String(256), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("revision", sa.String(128)),
        sa.Column("license", sa.String(128)),
        sa.Column("model_format", sa.String(64), nullable=False, server_default="unknown"),
        sa.Column("quantization", sa.String(64)),
        sa.Column("context_length", sa.Integer()),
        sa.Column("checksum_sha256", sa.String(64)),
        sa.Column("required_ram_mb", sa.Integer()),
        sa.Column("required_vram_mb", sa.Integer()),
        sa.Column("capabilities", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="registered"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_cloud_models_tenant_id", "cloud_models", ["tenant_id"])

    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            CREATE POLICY tenant_isolation ON {table}
            USING (tenant_id = current_setting('app.tenant_id', true))
            WITH CHECK (tenant_id = current_setting('app.tenant_id', true))
        """)

    op.execute("""
        CREATE OR REPLACE FUNCTION tiger_cloud_reject_append_only_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'cloud task events and checkpoints are append-only';
        END;
        $$ LANGUAGE plpgsql
    """)
    for table in ("cloud_task_events", "cloud_checkpoints"):
        op.execute(f"""
            CREATE TRIGGER trg_{table}_append_only
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION tiger_cloud_reject_append_only_mutation()
        """)


def downgrade():
    for table in ("cloud_checkpoints", "cloud_task_events"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS tiger_cloud_reject_append_only_mutation()")
    for table in reversed(_TABLES):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_cloud_models_tenant_id", table_name="cloud_models")
    op.drop_table("cloud_models")
    op.drop_index("ix_cloud_approvals_task_id", table_name="cloud_approvals")
    op.drop_index("ix_cloud_approvals_tenant_id", table_name="cloud_approvals")
    op.drop_table("cloud_approvals")
    op.drop_index("ix_cloud_checkpoints_task_id", table_name="cloud_checkpoints")
    op.drop_index("ix_cloud_checkpoints_tenant_id", table_name="cloud_checkpoints")
    op.drop_table("cloud_checkpoints")
    op.drop_index("ix_cloud_task_events_task_id", table_name="cloud_task_events")
    op.drop_index("ix_cloud_task_events_tenant_id", table_name="cloud_task_events")
    op.drop_table("cloud_task_events")
    op.drop_index("ix_cloud_tasks_workspace_id", table_name="cloud_tasks")
    op.drop_index("ix_cloud_tasks_tenant_id", table_name="cloud_tasks")
    op.drop_table("cloud_tasks")
    op.drop_index("ix_cloud_workspaces_tenant_id", table_name="cloud_workspaces")
    op.drop_table("cloud_workspaces")
    op.drop_index("ix_cloud_users_tenant_id", table_name="cloud_users")
    op.drop_table("cloud_users")
