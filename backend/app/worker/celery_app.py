"""Celery app. Retries live here (NF3): tasks retry on transient errors with exponential backoff."""

from __future__ import annotations

from celery import Celery

from app.core.logging import configure_logging
from app.core.settings import get_settings
from app.domain.policy import sla_sweep_interval_seconds

configure_logging()
_s = get_settings()

celery_app = Celery("support_triage", broker=_s.redis_url, backend=_s.redis_url, include=["app.worker.tasks"])
celery_app.conf.update(
    task_acks_late=True,  # a killed worker's task is redelivered → crash recovery
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue=_s.celery_queue,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    result_expires=3600,
    # unacked tasks of a dead worker come back after the visibility timeout (crash recovery)
    broker_transport_options={
        "visibility_timeout": _s.broker_visibility_timeout,
        "unacked_restore_interval": _s.broker_restore_interval,
        "unacked_restore_throttle": _s.broker_restore_throttle,
    },
    beat_schedule={
        "sla-sweep": {
            "task": "app.worker.tasks.sla_sweep_task",
            "schedule": float(sla_sweep_interval_seconds(demo_mode=_s.demo_mode)),
        },
        "retention": {"task": "app.worker.tasks.retention_task", "schedule": 6 * 3600.0},
        "recovery": {"task": "app.worker.tasks.recovery_sweep_task", "schedule": 60.0},
        **(
            {"imap-poll": {"task": "app.worker.tasks.imap_poll_task", "schedule": 30.0}}
            if _s.imap_enabled
            else {}
        ),
    },
    timezone="UTC",
)
app = celery_app
