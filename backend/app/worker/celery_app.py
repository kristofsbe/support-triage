"""Celery app. Retries live here (NF3): tasks retry on transient errors with exponential backoff."""

from __future__ import annotations

from celery import Celery

from app.core.logging import configure_logging
from app.core.settings import get_settings

configure_logging()
_s = get_settings()

celery_app = Celery("support_triage", broker=_s.redis_url, backend=_s.redis_url, include=["app.worker.tasks"])
celery_app.conf.update(
    task_acks_late=True,  # a killed worker's task is redelivered → crash recovery
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue="triage",
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    result_expires=3600,
    broker_transport_options={"visibility_timeout": 600},
    beat_schedule={
        "sla-sweep": {"task": "app.worker.tasks.sla_sweep_task", "schedule": float(_s.sla_beat_seconds)},
        "retention": {"task": "app.worker.tasks.retention_task", "schedule": 6 * 3600.0},
    },
    timezone="UTC",
)
app = celery_app
