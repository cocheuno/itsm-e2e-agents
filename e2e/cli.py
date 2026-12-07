"""Command line for doctor, discover, seed, teardown, tick, run, and scenarios."""

from __future__ import annotations

import argparse
import logging
import sys

from cm_agents.settings import SettingsError, redact_text

from e2e.doctor import run_doctor
from e2e.errors import WorldError
from e2e.settings import Settings, load_settings


class _RedactFilter(logging.Filter):
    def __init__(self, secrets: list[str]) -> None:
        super().__init__()
        self._secrets = [secret for secret in secrets if secret]

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_text(record.getMessage(), self._secrets)
        record.args = ()
        return True


def configure_logging(secrets: list[str]) -> None:
    logging.basicConfig(level=logging.INFO, force=True)
    redactor = _RedactFilter(secrets)
    for handler in logging.getLogger().handlers:
        handler.addFilter(redactor)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="e2e")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Check the instance, email, logins, and the change seed")
    sub.add_parser("discover", help="Run the Phase 0 probes and write docs/DISCOVERY.md")
    sub.add_parser("seed", help="Load the e2e world, the endpoint, and the service users")
    sub.add_parser("teardown", help="Remove the e2e world and leave the change seed")
    sub.add_parser("tick", help="Handle incidents, run detection, and advance open cases")
    run = sub.add_parser("run", help="Repeat ticks until one changes nothing")
    run.add_argument("--until-idle", action="store_true", required=True)
    scenario = sub.add_parser("scenario", help="Run an end-to-end scenario")
    scenario_sub = scenario.add_subparsers(dest="scenario_command", required=True)
    scenario_run = scenario_sub.add_parser("run", help="Run E01 through E12, or all")
    scenario_run.add_argument("name", help="E01 through E12, or all")
    scenario_run.add_argument(
        "--export",
        action="store_true",
        help="Write each case before that scenario deletes its records",
    )
    scenario_run.add_argument(
        "--export-dir",
        default="reports/cases",
        help="Folder for --export. Default reports/cases",
    )
    scenario_run.add_argument(
        "--metrics",
        action="store_true",
        help="Capture each case before cleanup and compare the metrics",
    )
    scenario_run.add_argument(
        "--metrics-dir",
        default="reports/metrics",
        help="Folder for --metrics. Default reports/metrics",
    )
    report = sub.add_parser("report", help="Read a report from ServiceNow")
    report_sub = report.add_subparsers(dest="report_command", required=True)
    report_held = report_sub.add_parser("held", help="List held cases and their reason codes")
    report_held.add_argument(
        "--from",
        dest="source",
        default="",
        help="JSONL capture from a scenario run. Omit to read ServiceNow.",
    )
    report_case = report_sub.add_parser("case", help="Export one case for the viewer")
    report_case.add_argument("name", help="E01 through E12")
    report_case.add_argument("--out", default="reports/cases", help="Folder. Default reports/cases")
    report_metrics = report_sub.add_parser(
        "metrics",
        help="Compare metrics with the scenario script or the seeded world",
    )
    report_metrics.add_argument(
        "--from",
        dest="source",
        default="",
        help="JSONL capture from a scenario run. Omit to read ServiceNow.",
    )
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except SettingsError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    configure_logging(settings.secret_values())
    try:
        if args.command == "doctor":
            report = run_doctor(settings)
            print(report.text())
            return 0 if report.ok else 1
        if args.command == "discover":
            from e2e.discover import run_discover

            return run_discover(settings)
        if args.command == "seed":
            from e2e.seed import run_seed

            return run_seed(settings)
        if args.command == "teardown":
            from e2e.teardown import run_teardown

            return run_teardown(settings)
        if args.command == "tick":
            from e2e.tick import run_tick

            run_tick(settings)
            return 0
        if args.command == "run":
            from e2e.tick import run_until_idle

            run_until_idle(settings)
            return 0
        if args.command == "report":
            return _report(settings, args)
        from e2e.reports.case_export import set_export_dir
        from e2e.reports.metric_capture import metrics_file, set_metrics_path
        from e2e.scenarios import run_scenarios

        if args.scenario_command != "run":
            raise WorldError("scenario command must be run")
        set_export_dir(args.export_dir if args.export else None)
        set_metrics_path(args.metrics_dir if args.metrics else None)
        try:
            code = run_scenarios(settings, args.name)
        finally:
            source = metrics_file()
            set_export_dir(None)
            set_metrics_path(None)
        if args.metrics and code == 0:
            from e2e.reports.metrics import report_metrics

            return report_metrics(settings, source=source)
        return code
    except WorldError as exc:
        print(str(exc), file=sys.stderr)
        return 1


def _report(settings: Settings, args: argparse.Namespace) -> int:
    if args.report_command == "held":
        from e2e.reports.held import report_held, report_held_from

        if args.source:
            return report_held_from(args.source)
        return report_held(settings)
    if args.report_command == "case":
        from e2e.reports.case_export import export_scenario

        export_scenario(settings, args.name, args.out)
        return 0
    if args.report_command == "metrics":
        from e2e.reports.metrics import report_metrics

        return report_metrics(settings, source=args.source or None)
    raise WorldError("report command must be held, case, or metrics")


if __name__ == "__main__":
    raise SystemExit(main())
