from datetime import datetime

from sqlalchemy import String, DateTime,Index, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
import uuid

from .rag_base import SQLAlchemyBase

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from .asset import Asset
    from .project import Project
    
    
    
class CeleryTaskExecution(SQLAlchemyBase):

    __tablename__ = "celery_task_executions"

    execution_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    task_name: Mapped[str] = mapped_column(String, nullable=False)
    task_args_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # SHA-256 hash of task arguments
    celery_task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=True)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default='PENDING')

    task_args: Mapped[dict] = mapped_column(JSONB, nullable=True)
    result: Mapped[dict] = mapped_column(JSONB, nullable=True)

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), onupdate=func.now(), nullable=True)

    __table_args__ = (
        Index('ixz_task_name_args_celery_hash', task_name, task_args_hash, celery_task_id, unique=True),
        Index('ixz_task_execution_status', status),
        Index('ixz_task_execution_created_at', created_at),
        Index('ixz_celery_task_id', celery_task_id),
    )    