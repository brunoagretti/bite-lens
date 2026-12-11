from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import ForeignKeyConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from bitelens.db import Base
from bitelens.retrieval.embeddings import DIMENSIONS


class EquivalenceEmbedding(Base):
    __tablename__ = "equivalence_embeddings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            ondelete="CASCADE",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    version_id: Mapped[UUID] = mapped_column(primary_key=True)
    model_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    embedding: Mapped[list[float]] = mapped_column(VECTOR(DIMENSIONS))
