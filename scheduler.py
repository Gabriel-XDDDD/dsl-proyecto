"""Línea de comandos del scheduler: ``python scheduler.py --help``."""

import argparse
import logging
import sys
from dataclasses import replace
from pathlib import Path

from app import create_app
from app.scheduling.config import ScheduleConfigError, load_schedules
from app.scheduling.delivery import DeliveryError, delivery_from_env
from app.scheduling.history import ExecutionHistory
from app.scheduling.runner import ReportJobRunner
from app.scheduling.service import build_scheduler

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT / "config" / "schedules.json"
DEFAULT_OUTPUT = ROOT / "generated_reports"


class FailingDelivery:
    """Provoca fallos en los primeros envíos para demostrar los reintentos."""

    def __init__(self, delivery, failures):
        self.delivery = delivery
        self.sender = delivery.sender
        self.remaining = failures

    def send(self, message):
        if self.remaining > 0:
            self.remaining -= 1
            raise DeliveryError("Fallo de envío simulado.")
        return self.delivery.send(message)


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Envío programado de reportes.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("list", help="Muestra las programaciones.")

    run = commands.add_parser("run", help="Ejecuta una programación ahora.")
    run.add_argument("schedule_id")
    run.add_argument("--simulate-failures", type=int, default=0, metavar="N")
    run.add_argument("--retry-delay", type=float, metavar="SEGUNDOS")

    start = commands.add_parser("start", help="Inicia el scheduler.")
    start.add_argument("--demo-seconds", type=int, metavar="N")

    history = commands.add_parser("history", help="Muestra los últimos intentos.")
    history.add_argument("--limit", type=int, default=20)
    return parser.parse_args(argv)


def configure_logging():
    """Muestra el scheduler y solo los errores del resto de librerías."""
    handler = logging.StreamHandler()
    handler.addFilter(
        lambda record: record.levelno >= logging.ERROR
        or record.name.startswith(("app.scheduling", "apscheduler"))
    )
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(message)s", handlers=[handler]
    )


def main(argv=None):
    args = parse_args(argv)
    configure_logging()
    history = ExecutionHistory(args.output / "history.jsonl")

    if args.command == "history":
        for entry in history.entries(args.limit):
            print(
                f"{entry['timestamp']}  {entry['schedule_id']}  "
                f"intento {entry['attempt']}  {entry['status']}  {entry['detail']}"
            )
        return 0

    try:
        schedules = load_schedules(args.config)
        delivery = delivery_from_env(args.output / "outbox")
    except (ScheduleConfigError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2

    if args.command == "list":
        for item in schedules:
            state = "activa" if item.enabled else "inactiva"
            print(
                f"{item.id}: {item.report_id} | {item.frequency} "
                f"{item.cron_fields()} | rol {item.role} | {state}"
            )
        return 0

    if args.command == "run":
        schedule = next((s for s in schedules if s.id == args.schedule_id), None)
        if schedule is None:
            print(f"No existe la programación '{args.schedule_id}'.", file=sys.stderr)
            return 2
        if args.retry_delay is not None:
            schedule = replace(schedule, retry_delay_seconds=args.retry_delay)
        if args.simulate_failures:
            delivery = FailingDelivery(delivery, args.simulate_failures)
        runner = ReportJobRunner(create_app(), delivery, history)
        return 0 if runner.run(schedule) else 1

    runner = ReportJobRunner(create_app(), delivery, history)
    scheduler = build_scheduler(schedules, runner, demo_seconds=args.demo_seconds)
    print("Scheduler activo (hora de Lima). Ctrl+C para detener.")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("Scheduler detenido.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
