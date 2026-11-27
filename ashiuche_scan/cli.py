import argparse
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from .formatters import format_report
from .rules import SEVERITIES, scan


def iso_date(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("expected YYYY-MM-DD")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ashiuche-scan", usage="%(prog)s [scan] PATH [options]")
    parser.add_argument("path", type=Path)
    parser.add_argument("--format", choices=("text", "md", "json", "sarif"), default="text")
    parser.add_argument("--as-of", type=iso_date, default=datetime.now(timezone.utc).date())
    parser.add_argument("--warn-days", type=int, default=90)
    parser.add_argument("--fail-on", choices=("none", *SEVERITIES), default="none")
    parser.add_argument("--output", type=Path)
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["scan"]:
        args.pop(0)
    opts = parser.parse_args(args)
    if opts.warn_days < 0:
        parser.error("--warn-days must be nonnegative")
    path = opts.path
    if not path.is_dir() and not (path.is_file() and path.suffix == ".tf"):
        parser.error("path must be a directory or a .tf file")
    if opts.output and opts.output.suffix == ".tf":
        parser.error("output must not overwrite Terraform source")
    try:
        report = scan(path, opts.as_of, opts.warn_days)
        base = path if path.is_dir() else path.parent
        workspace = Path(os.environ.get("GITHUB_WORKSPACE", Path.cwd())).resolve()
        prefix = ""
        if base.resolve().is_relative_to(workspace):
            rel = base.resolve().relative_to(workspace).as_posix()
            prefix = "" if rel == "." else rel + "/"
        result = format_report(report, opts.format, prefix)
        if opts.output:
            opts.output.write_text(result, encoding="utf-8")
        else:
            sys.stdout.write(result)
        for entry in report["skipped_files"]:
            print(f"Warning: skipped {entry['file']}: {entry['reason']}", file=sys.stderr)
    except OSError as error:
        parser.error(str(error))
    if opts.fail_on == "none":
        return 0
    limit = SEVERITIES.index(opts.fail_on)
    return int(any(SEVERITIES.index(f["severity"]) <= limit for f in report["findings"]))
