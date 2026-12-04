"""add encrypted GitHub App connections

Revision ID: 0005_github_connections
Revises: 0004_instagram_connections
"""
from alembic import op

revision = "0005_github_connections"
down_revision = "0004_instagram_connections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE IF NOT EXISTS github_connections (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      user_id uuid NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
      github_user_id varchar(100) NOT NULL UNIQUE,
      username varchar(255) NOT NULL,
      avatar_url varchar(2048), installation_id varchar(100),
      encrypted_access_token text NOT NULL,
      encrypted_refresh_token text,
      token_expires_at timestamptz, refresh_token_expires_at timestamptz,
      status varchar(30) NOT NULL DEFAULT 'connected',
      created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
    )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_github_connections_installation_id ON github_connections(installation_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_github_connections_status ON github_connections(status)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS github_connections")
