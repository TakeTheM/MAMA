"""Store the latest public trend snapshot for each configured source."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "social_trend_snapshots",
        sa.Column("source", sa.String(20), primary_key=True),
        sa.Column("collected_at", sa.DateTime()),
        sa.Column("keywords", sa.JSON(), nullable=False),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    if op.get_context().dialect.name == "postgresql":
        op.execute("ALTER TABLE social_trend_snapshots ENABLE ROW LEVEL SECURITY")
    op.execute("INSERT INTO social_trend_snapshots (source, keywords) VALUES ('youtube', '[]'), ('instagram', '[]')")


def downgrade():
    op.drop_table("social_trend_snapshots")
