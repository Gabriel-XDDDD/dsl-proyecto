"""Registra las programaciones en APScheduler."""

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

DEFAULT_TIMEZONE = "America/Lima"


def build_scheduler(schedules, runner, *, timezone=DEFAULT_TIMEZONE,
                    demo_seconds=None, scheduler_class=BlockingScheduler):
    """Create a scheduler with one job per enabled schedule.

    ``demo_seconds`` reemplaza el calendario por un intervalo corto para poder
    mostrar la ejecución automática sin esperar al día siguiente.
    """
    scheduler = scheduler_class(timezone=timezone)
    for schedule in schedules:
        if not schedule.enabled:
            continue
        if demo_seconds:
            trigger = IntervalTrigger(seconds=demo_seconds, timezone=timezone)
        else:
            trigger = CronTrigger(timezone=timezone, **schedule.cron_fields())
        scheduler.add_job(
            runner.run,
            trigger,
            args=[schedule],
            id=schedule.id,
            # Evita ejecuciones solapadas o acumuladas.
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
    return scheduler
