"""CLI exit codes: success=0, operational failure/partial=1, invalid arguments=2."""

import argparse
import sqlite3
import sys

from .core import ArtifactError, dumps, identifier, root_path, safe_path


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def nonnegative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be a nonnegative integer")
    return number


def cli_identifier(value):
    try:
        return identifier(value)
    except ArtifactError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser():
    parser = argparse.ArgumentParser(description="Acquire once, parse offline, audit reproducibly.")
    parser.add_argument("--data-dir", default="data", help="Artifact root (default: data)")
    parser.add_argument("--reports-dir", default="reports", help="Derived reports root")
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, help_text):
        sub = commands.add_parser(name, help=help_text)
        # Accept roots both before and after the subcommand.
        sub.add_argument("--data-dir", default=argparse.SUPPRESS)
        sub.add_argument("--reports-dir", default=argparse.SUPPRESS)
        return sub

    crawl = command("crawl", "Acquire category pages and product HTML")
    crawl.add_argument("--max-products", type=positive)
    crawl.add_argument("--recover", type=cli_identifier, metavar="RUN_ID")
    recover = command("recover", "Acquire known pending URLs in a new linked run")
    recover.add_argument("--run-id", required=True, type=cli_identifier)
    recover.add_argument("--max-products", type=positive)
    inspect = command("inspect", "Inspect pending URLs, orphan documents and integrity")
    inspect.add_argument("--run-id", required=True, type=cli_identifier)
    parse = command("parse", "Parse immutable HTML without network access")
    parse.add_argument("--run-id", required=True, type=cli_identifier)
    parse.add_argument("--name-selector", default=".product_main h1")
    audit = command("audit", "Normalize, validate and export a saved parse")
    audit.add_argument("--parse-id", required=True, type=cli_identifier)
    audit.add_argument("--max-age-days", type=nonnegative)
    audit.add_argument("--sqlite", nargs="?", const="catalog.sqlite3", metavar="RELATIVE_PATH")
    report = command("report", "Regenerate reports without rerunning quality rules")
    report.add_argument("--audit-id", required=True, type=cli_identifier)
    persist = command("persist", "Idempotently import an audit into SQLite")
    persist.add_argument("--audit-id", required=True, type=cli_identifier)
    persist.add_argument("--sqlite", default="catalog.sqlite3", metavar="RELATIVE_PATH")
    demo = command("demo", "Run a synthetic offline pipeline and selector-change experiment")
    demo.add_argument("--sqlite", default="catalog.sqlite3", metavar="RELATIVE_PATH")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        root_path(args.data_dir)
        root_path(args.reports_dir)
        if getattr(args, "sqlite", None):
            safe_path(args.data_dir, args.sqlite)
    except ArtifactError as exc:
        parser.error(str(exc))
    try:
        match args.command:
            case "crawl" | "recover":
                from .spider import crawl

                result = crawl(
                    args.data_dir,
                    max_products=args.max_products,
                    recover=args.run_id if args.command == "recover" else args.recover,
                )
            case "inspect":
                from .acquisition import inspect_run

                result = inspect_run(args.data_dir, args.run_id)
            case "parse":
                from .parser import parse_run, validate_selector

                try:
                    validate_selector(args.name_selector)
                except ValueError as exc:
                    parser.error(str(exc))
                result = parse_run(args.data_dir, args.run_id, name_selector=args.name_selector)
            case "audit":
                from .audit import audit_parse

                result = audit_parse(args.data_dir, args.parse_id, max_age_days=args.max_age_days)
                if args.sqlite:
                    from .database import persist_audit

                    result["persistence"] = persist_audit(
                        args.data_dir, result["audit_id"], sqlite_path=args.sqlite
                    )
            case "report":
                from .report import generate_report

                result = generate_report(args.data_dir, args.reports_dir, args.audit_id)
            case "persist":
                from .database import persist_audit

                result = persist_audit(args.data_dir, args.audit_id, sqlite_path=args.sqlite)
            case "demo":
                from .demo import run_demo

                result = run_demo(args.data_dir, args.reports_dir, sqlite_path=args.sqlite)
        print(dumps(result))
        partial = result.get("status", "complete") != "complete"
        partial |= (
            result.get("source_status", "complete") != "complete"
            if args.command == "report"
            else False
        )
        if args.command == "inspect":
            partial |= bool(result["pending"] or result["errors"] or result["orphans"])
        return int(partial)
    except KeyboardInterrupt:
        print(
            "Interrupted; inspect the latest artifact directory before recovery.", file=sys.stderr
        )
        return 1
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        sqlite3.Error,
        ImportError,
        LookupError,
    ) as exc:
        print(f"Operational failure: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
