import hashlib
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, delete, text

from ..models import CeleryTaskExecution


class IdempotencyManager:

    def __init__(self, db_client, db_engine):
        self.db_client = db_client
        self.db_engine = db_engine

    def create_args_hash(self, task_name: str, task_args: dict) -> str:
        combined_data = {
            **task_args,
            "task_name": task_name
        }

        json_string = json.dumps(combined_data, sort_keys=True, default=str)

        return hashlib.sha256(json_string.encode()).hexdigest()


    @staticmethod
    def _convert_task_id(celery_task_id: str | UUID | None) -> UUID | None:

        if celery_task_id is None:
            return None

        if isinstance(celery_task_id, UUID):
            return celery_task_id

        return UUID(celery_task_id)



    async def update_task_status(self, execution_id: int, status: str, result: dict = None):
        """Update task status and result."""

        session = self.db_client()

        try:
            task_record = await session.get(CeleryTaskExecution, execution_id)

            if task_record:
                task_record.status = status

                if status == 'STARTED':
                    task_record.started_at = datetime.now(timezone.utc)

                if result is not None:
                    task_record.result = result

                if status in ['SUCCESS', 'FAILURE']:
                    task_record.completed_at = datetime.now(timezone.utc)

                await session.commit()

        finally:
            await session.close()



    async def get_existing_task(self, task_name: str, task_args: dict, celery_task_id: str) -> CeleryTaskExecution:
        """Check if task with same name, args and Celery ID already exists."""

        args_hash = self.create_args_hash(task_name, task_args)
        celery_task_id = self._convert_task_id(celery_task_id)
        session = self.db_client()

        try:
            stmt = select(CeleryTaskExecution).where(
                CeleryTaskExecution.celery_task_id == celery_task_id,
                CeleryTaskExecution.task_name == task_name,
                CeleryTaskExecution.task_args_hash == args_hash
            )

            result = await session.execute(stmt)

            return result.scalar_one_or_none()

        finally:
            await session.close()



    async def should_execute_task( self, task_name: str, task_args: dict,
        celery_task_id: str, task_time_limit: int = 600 ) -> tuple[bool, CeleryTaskExecution | None]:
        """
        Atomically check and claim a task execution.
        Returns:
            (should_execute, task_record)
        """

        args_hash = self.create_args_hash(task_name, task_args)
        celery_task_id = self._convert_task_id(celery_task_id)
        session = self.db_client()

        try:
            # 1. Acquire transaction-level advisory lock
            lock_key = f"{task_name}:{args_hash}:{celery_task_id}"

            await session.execute(
                text("""
                    SELECT pg_advisory_xact_lock(
                        hashtextextended(:lock_key, 0)
                    )
                """),
                {"lock_key": lock_key}
            )

            # 2. Check for an existing task
            stmt = select(CeleryTaskExecution).where(
                CeleryTaskExecution.celery_task_id == celery_task_id,
                CeleryTaskExecution.task_name == task_name,
                CeleryTaskExecution.task_args_hash == args_hash
            )

            result = await session.execute(stmt)
            existing_task = result.scalar_one_or_none()

            # 3. Create a new task record if it doesn't exist
            if not existing_task:

                task_record = CeleryTaskExecution(
                    task_name=task_name,
                    task_args_hash=args_hash,
                    task_args=task_args,
                    celery_task_id=celery_task_id,
                    status='PENDING',
                    started_at=None
                )

                session.add(task_record)

                await session.flush()
                await session.commit()
                await session.refresh(task_record)

                return True, task_record

            # 4. Don't execute successfully completed tasks
            if existing_task.status == 'SUCCESS':
                return False, existing_task

            # 5. Check whether the existing task is stuck
            if existing_task.status in ['PENDING', 'STARTED', 'RETRY']:

                if existing_task.status == 'PENDING':
                    reference_time = (
                        existing_task.updated_at
                        or existing_task.created_at
                    )

                elif existing_task.status == 'RETRY':
                    reference_time = (
                        existing_task.updated_at
                        or existing_task.started_at
                        or existing_task.created_at
                    )

                else:  # STARTED
                    reference_time = (
                        existing_task.started_at
                        or existing_task.updated_at
                        or existing_task.created_at
                    )

                if reference_time:

                    time_elapsed = (datetime.now(timezone.utc) - reference_time).total_seconds()

                    if time_elapsed <= task_time_limit + 60:
                        return False, existing_task

            # 6. Allow re-execution after failure or timeout
            existing_task.status = 'PENDING'
            existing_task.started_at = None
            existing_task.completed_at = None
            existing_task.updated_at = datetime.now(timezone.utc)

            await session.commit()
            await session.refresh(existing_task)

            return True, existing_task

        except Exception:
            await session.rollback()
            raise

        finally:
            await session.close()

    async def cleanup_old_tasks(self, time_retention: int = 86400) -> int:
        """
        Delete old completed task records older than time_retention seconds.
        """

        cutoff_time = datetime.now(timezone.utc) - timedelta(seconds=time_retention)

        session = self.db_client()

        try:
            stmt = delete(CeleryTaskExecution).where(
                CeleryTaskExecution.created_at < cutoff_time,
                CeleryTaskExecution.status.notin_(["PENDING", "STARTED"])
            )

            result = await session.execute(stmt)
            await session.commit()

            return result.rowcount or 0

        except Exception:
            await session.rollback()
            raise

        finally:
            await session.close()