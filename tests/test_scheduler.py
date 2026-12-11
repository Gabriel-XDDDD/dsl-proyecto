import email
import smtplib
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from apscheduler.schedulers.background import BackgroundScheduler

import scheduler as cli
from app import create_app
from app.scheduling import delivery as delivery_module
from app.scheduling.config import ScheduleConfigError, load_schedules, parse_schedule
from app.scheduling.delivery import (
    DeliveryError,
    OutboxDelivery,
    PermanentDeliveryError,
    SmtpDelivery,
    build_message,
    delivery_from_env,
)
from app.scheduling.history import ExecutionHistory
from app.scheduling.runner import ReportJobRunner
from app.scheduling.service import build_scheduler

LIMA = ZoneInfo("America/Lima")


def schedule_data(**changes):
    data = {
        "id": "prueba",
        "report_id": "sample_report",
        "frequency": "daily",
        "time": "08:00",
        "recipients": ["equipo@example.com"],
    }
    data.update(changes)
    return data


class FakeDelivery:
    sender = "reportes@example.com"

    def __init__(self, errors=()):
        self.errors = list(errors)
        self.sent = []

    def send(self, message):
        if self.errors:
            raise self.errors.pop(0)
        self.sent.append(message)
        return "memoria"


def make_runner(tmp_path, delivery, waits=None, app=None):
    return ReportJobRunner(
        app or create_app({"TESTING": True}),
        delivery,
        ExecutionHistory(tmp_path / "history.jsonl"),
        sleep=(waits if waits is not None else []).append,
        pdf_builder=lambda html, static_dir: b"%PDF-prueba",
    )


@pytest.mark.parametrize(
    "changes, now, expected",
    [
        ({}, datetime(2026, 12, 11, 9), datetime(2026, 12, 12, 8)),
        (
            {"frequency": "weekly", "day_of_week": "mon"},
            datetime(2026, 12, 11, 9),
            datetime(2026, 12, 14, 8),
        ),
        (
            {"frequency": "monthly", "day_of_month": 1},
            datetime(2026, 12, 11, 9),
            datetime(2027, 1, 1, 8),
        ),
        (
            {"frequency": "monthly", "day_of_month": "last"},
            datetime(2027, 2, 1, 9),
            datetime(2027, 2, 28, 8),
        ),
    ],
)
def test_next_execution_follows_frequency(changes, now, expected):
    scheduler = build_scheduler(
        [parse_schedule(schedule_data(**changes))],
        runner=type("Runner", (), {"run": lambda self, s: None})(),
        scheduler_class=BackgroundScheduler,
    )
    trigger = scheduler.get_jobs()[0].trigger

    next_run = trigger.get_next_fire_time(None, now.replace(tzinfo=LIMA))

    assert next_run == expected.replace(tzinfo=LIMA)


def test_disabled_schedules_are_not_registered_and_demo_uses_interval():
    runner = type("Runner", (), {"run": lambda self, s: None})()
    scheduler = build_scheduler(
        [
            parse_schedule(schedule_data()),
            parse_schedule(schedule_data(id="apagada", enabled=False)),
        ],
        runner,
        demo_seconds=5,
        scheduler_class=BackgroundScheduler,
    )

    jobs = scheduler.get_jobs()

    assert [job.id for job in jobs] == ["prueba"]
    assert jobs[0].trigger.interval.total_seconds() == 5


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "con espacios"},
        {"report_id": "../secreto"},
        {"frequency": "yearly"},
        {"time": "25:00"},
        {"recipients": []},
        {"recipients": ["sin-arroba"]},
        {"role": "root"},
        {"day_of_week": 1},
        {"day_of_month": 31},
        {"max_attempts": 0},
        {"retry_delay_seconds": -1},
        {"enabled": "false"},
    ],
)
def test_invalid_schedule_is_rejected(changes):
    with pytest.raises(ScheduleConfigError):
        parse_schedule(schedule_data(**changes))


@pytest.mark.parametrize(
    "content",
    ["{", "[]", '{"schedules": [1]}'],
)
def test_invalid_file_is_rejected(tmp_path, content):
    path = tmp_path / "schedules.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(ScheduleConfigError):
        load_schedules(path)


def test_duplicate_ids_are_rejected(tmp_path):
    import json

    path = tmp_path / "schedules.json"
    path.write_text(
        json.dumps({"schedules": [schedule_data(), schedule_data()]}),
        encoding="utf-8",
    )

    with pytest.raises(ScheduleConfigError):
        load_schedules(path)


def test_project_schedules_cover_the_three_frequencies():
    schedules = load_schedules(cli.DEFAULT_CONFIG)

    assert {s.frequency for s in schedules} == {"daily", "weekly", "monthly"}
    data_dir = cli.ROOT / "data"
    assert all((data_dir / f"{s.report_id}.json").is_file() for s in schedules)


def test_report_is_sent_with_pdf_attached(tmp_path):
    delivery = FakeDelivery()
    runner = make_runner(tmp_path, delivery)

    assert runner.run(parse_schedule(schedule_data())) is True

    attachment = next(delivery.sent[0].iter_attachments())
    assert attachment.get_filename() == "sample_report.pdf"
    assert attachment.get_content() == b"%PDF-prueba"
    assert runner.history.entries()[-1]["status"] == "sent"


def test_temporary_failures_are_retried_with_backoff(tmp_path):
    waits = []
    delivery = FakeDelivery([DeliveryError("uno"), DeliveryError("dos")])
    runner = make_runner(tmp_path, delivery, waits)

    assert runner.run(parse_schedule(schedule_data(retry_delay_seconds=10)))

    assert waits == [10, 20]
    statuses = [entry["status"] for entry in runner.history.entries()]
    assert statuses == ["retrying", "retrying", "sent"]


def test_gives_up_after_max_attempts(tmp_path):
    waits = []
    runner = make_runner(tmp_path, FakeDelivery([DeliveryError("x")] * 5), waits)

    assert runner.run(parse_schedule(schedule_data(max_attempts=3))) is False

    assert len(waits) == 2
    assert runner.history.entries()[-1]["status"] == "failed"
    assert runner.history.entries()[-1]["attempt"] == 3


def test_permanent_errors_are_not_retried(tmp_path):
    waits = []
    runner = make_runner(tmp_path, FakeDelivery(), waits)

    assert runner.run(parse_schedule(schedule_data(report_id="no_existe"))) is False

    assert waits == []
    assert len(runner.history.entries()) == 1


@pytest.mark.parametrize("content", ["{", "[]"])
def test_invalid_report_data_fails_once(tmp_path, content):
    (tmp_path / "malo.json").write_text(content, encoding="utf-8")
    app = create_app({"TESTING": True, "REPORT_DATA_DIR": tmp_path})
    runner = make_runner(tmp_path, FakeDelivery(), app=app)

    assert runner.run(parse_schedule(schedule_data(report_id="malo"))) is False
    assert len(runner.history.entries()) == 1


def sample_message():
    return build_message(
        "a@example.com", ["b@example.com"], "Asunto", "Texto", b"%PDF", "r.pdf"
    )


def test_outbox_saves_readable_email(tmp_path):
    path = OutboxDelivery(tmp_path / "outbox").send(sample_message())

    with open(path, "rb") as saved:
        assert email.message_from_binary_file(saved)["Subject"] == "Asunto"


class FakeSMTP:
    error = None
    refused = {}

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self, context):
        pass

    def login(self, user, password):
        pass

    def send_message(self, message):
        if self.error:
            raise self.error
        return self.refused


@pytest.mark.parametrize(
    "error, refused, expected",
    [
        (None, {}, None),
        (smtplib.SMTPServerDisconnected("caído"), {}, DeliveryError),
        (smtplib.SMTPAuthenticationError(535, b"no"), {}, PermanentDeliveryError),
        (None, {"b@example.com": (550, b"no")}, PermanentDeliveryError),
    ],
)
def test_smtp_delivery(monkeypatch, error, refused, expected):
    monkeypatch.setattr(FakeSMTP, "error", error)
    monkeypatch.setattr(FakeSMTP, "refused", refused)
    monkeypatch.setattr(delivery_module.smtplib, "SMTP", FakeSMTP)
    smtp = SmtpDelivery("smtp.example.com", "a@example.com", user="u", password="p")

    if expected is None:
        assert smtp.send(sample_message()) == "smtp://smtp.example.com:587"
    else:
        with pytest.raises(expected):
            smtp.send(sample_message())


def test_delivery_is_chosen_from_environment(tmp_path):
    assert isinstance(delivery_from_env(tmp_path, {}), OutboxDelivery)
    smtp = delivery_from_env(
        tmp_path,
        {"DELIVERY_MODE": "smtp", "SMTP_HOST": "h", "SMTP_FROM": "a@example.com"},
    )
    assert isinstance(smtp, SmtpDelivery)
    for environ in ({"DELIVERY_MODE": "smtp"}, {"DELIVERY_MODE": "otro"}):
        with pytest.raises(ValueError):
            delivery_from_env(tmp_path, environ)


def test_cli_list_run_and_history(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DELIVERY_MODE", raising=False)
    output = ["--output", str(tmp_path)]

    assert cli.main(output + ["list"]) == 0
    assert cli.main(
        output
        + ["run", "ventas-semanal", "--simulate-failures", "1", "--retry-delay", "0"]
    ) == 0
    assert cli.main(output + ["history"]) == 0
    assert cli.main(output + ["run", "no-existe"]) == 2

    printed = capsys.readouterr().out
    assert "retrying" in printed and "sent" in printed
    assert len(list((tmp_path / "outbox").glob("*.eml"))) == 1
