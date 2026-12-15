"""Per-user feature permission overrides for regular platform users."""

import sqlalchemy as sa
from alembic import op

revision = "0056_user_permissions"
down_revision = "0055_target_versions"
branch_labels = depends_on = None

TABLE = "user_permission"


def upgrade():
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("platform_user.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("permission_key", sa.String(64), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("updated_by", sa.String(256), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint(
            "user_id", "permission_key", name="uq_user_permission_user_key"
        ),
    )
    op.create_index("ix_user_permission_user_id", TABLE, ["user_id"])


def downgrade():
    op.drop_index("ix_user_permission_user_id", table_name=TABLE)
    op.drop_table(TABLE)