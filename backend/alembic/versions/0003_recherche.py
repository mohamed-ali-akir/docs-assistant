"""Recherche : vecteur d'embedding (index HNSW) et plein texte (index GIN).

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Contexte du passage (« Titre > Section ») : indexé avec le texte, donné à l'embedding.
    op.add_column("chunks", sa.Column("context", sa.Text(), nullable=False, server_default=""))
    op.alter_column("chunks", "context", server_default=None)
    op.add_column("chunks", sa.Column("embedding", Vector(1024), nullable=True))
    # HNSW : graphe de voisinage, recherche approchée en O(log n) ; cosinus car vecteurs normalisés.
    op.execute(
        "CREATE INDEX ix_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops)"
    )
    # Plein texte : colonne calculée par Postgres, toujours à jour avec section et contenu.
    op.execute(
        "ALTER TABLE chunks ADD COLUMN search_vector tsvector GENERATED ALWAYS AS "
        "(to_tsvector('english', context || ' ' || content)) STORED"
    )
    op.execute("CREATE INDEX ix_chunks_search_vector ON chunks USING gin (search_vector)")


def downgrade() -> None:
    op.drop_index("ix_chunks_search_vector", table_name="chunks")
    op.drop_column("chunks", "search_vector")
    op.drop_index("ix_chunks_embedding", table_name="chunks")
    op.drop_column("chunks", "embedding")
    op.drop_column("chunks", "context")
