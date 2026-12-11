"""Lee y valida las programaciones definidas en ``config/schedules.json``."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from ..permissions import DEFAULT_ROLE, ROLE_LABELS

FREQUENCIES = ("daily", "weekly", "monthly")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]+")
EMAIL_PATTERN = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+")


class ScheduleConfigError(ValueError):
    """The schedules file is missing or invalid."""


@dataclass(frozen=True)
class Schedule:
    id: str
    report_id: str
    frequency: str
    hour: int
    minute: int
    recipients: tuple
    role: str = DEFAULT_ROLE
    day_of_week: str = "mon"
    day_of_month: object = 1
    max_attempts: int = 3
    retry_delay_seconds: float = 60
    enabled: bool = True

    def cron_fields(self):
        """Arguments for APScheduler's ``CronTrigger``."""
        fields = {"hour": self.hour, "minute": self.minute}
        if self.frequency == "weekly":
            fields["day_of_week"] = self.day_of_week
        elif self.frequency == "monthly":
            fields["day"] = self.day_of_month
        return fields


def _require(condition, schedule_id, message):
    if not condition:
        raise ScheduleConfigError(f"Programación '{schedule_id}': {message}")


def _is_int(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def parse_schedule(data):
    if not isinstance(data, dict):
        raise ScheduleConfigError("Cada programación debe ser un objeto JSON.")

    schedule_id = data.get("id")
    for key in ("id", "report_id"):
        value = data.get(key)
        _require(
            isinstance(value, str) and NAME_PATTERN.fullmatch(value),
            schedule_id,
            f"'{key}' solo admite letras, números, '_' y '-'.",
        )

    frequency = data.get("frequency")
    _require(
        frequency in FREQUENCIES,
        schedule_id,
        "'frequency' debe ser daily, weekly o monthly.",
    )

    time_text = data.get("time")
    match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", str(time_text))
    _require(match, schedule_id, "'time' debe tener el formato HH:MM (24 h).")

    recipients = data.get("recipients")
    _require(
        isinstance(recipients, list)
        and recipients
        and all(
            isinstance(item, str) and EMAIL_PATTERN.fullmatch(item)
            for item in recipients
        ),
        schedule_id,
        "'recipients' debe ser una lista de correos válidos.",
    )

    role = data.get("role", DEFAULT_ROLE)
    _require(
        isinstance(role, str) and role in ROLE_LABELS,
        schedule_id,
        f"el rol {role!r} no existe.",
    )

    day_of_week = data.get("day_of_week", "mon")
    _require(
        day_of_week in WEEKDAYS,
        schedule_id,
        f"'day_of_week' debe ser uno de {', '.join(WEEKDAYS)}.",
    )

    # Se limita a 28 para que no se salte ningún mes; "last" es el último día.
    day_of_month = data.get("day_of_month", 1)
    _require(
        day_of_month == "last" or _is_int(day_of_month, 1, 28),
        schedule_id,
        "'day_of_month' debe estar entre 1 y 28, o ser \"last\".",
    )

    max_attempts = data.get("max_attempts", 3)
    _require(
        _is_int(max_attempts, 1, 10),
        schedule_id,
        "'max_attempts' debe ser un entero entre 1 y 10.",
    )

    delay = data.get("retry_delay_seconds", 60)
    _require(
        type(delay) in (int, float) and 0 <= delay <= 3600,
        schedule_id,
        "'retry_delay_seconds' debe estar entre 0 y 3600.",
    )

    enabled = data.get("enabled", True)
    _require(type(enabled) is bool, schedule_id, "'enabled' debe ser true o false.")

    return Schedule(
        id=schedule_id,
        report_id=data["report_id"],
        frequency=frequency,
        hour=int(match[1]),
        minute=int(match[2]),
        recipients=tuple(recipients),
        role=role,
        day_of_week=day_of_week,
        day_of_month=day_of_month,
        max_attempts=max_attempts,
        retry_delay_seconds=delay,
        enabled=enabled,
    )


def load_schedules(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ScheduleConfigError(f"No se pudo leer {path}: {error}") from error

    if not isinstance(data, dict) or not isinstance(data.get("schedules"), list):
        raise ScheduleConfigError("El archivo debe contener la lista 'schedules'.")

    schedules = [parse_schedule(item) for item in data["schedules"]]
    ids = [schedule.id for schedule in schedules]
    if len(ids) != len(set(ids)):
        raise ScheduleConfigError("Hay programaciones con el mismo 'id'.")
    return schedules
