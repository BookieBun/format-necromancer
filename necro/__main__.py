"""Command line: python -m necro verify SCHEMA --train DIR [--heldout DIR]
               python -m necro session new|status|finish
               python -m necro app"""

import argparse
import json
import sys
from pathlib import Path

from .gate import Limits, verify
from .session import DEFAULT_ROOT, MAX_ATTEMPTS, Session, SessionError

EXIT = {"ACCEPT": 0, "REJECT": 1, "UNTESTABLE": 2, "ERROR": 3}
SHOWN_PER_STAGE = 5


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse would exit 2, which here means UNTESTABLE.
        self.print_usage(sys.stderr)
        self.exit(EXIT["ERROR"], f"{self.prog}: error: {message}\n")


def render(report) -> str:
    lines = [f"schema {report['schema']}"]
    for stage in report["stages"]:
        lines.append(f"  {stage['id']} {stage['name']:24s} {stage['status'].upper()}")
        for item in stage["detail"][:SHOWN_PER_STAGE]:
            lines.append(f"       {item}")
        hidden = len(stage["detail"]) - SHOWN_PER_STAGE
        if hidden > 0:
            lines.append(f"       ... and {hidden} more")
    
    # Show coverage summary if available
    for label, key in (("training", "train"), ("held-out", "heldout")):
        cov = report.get("coverage", {}).get(key)
        if cov and cov.get("total_bytes"):
            lines.append(f"  {label} coverage:")
            lines.append(f"       structural: {100 * cov['structural_share']:.1f}%  "
                        f"raw: {100 * cov['raw_share']:.1f}%  "
                        f"(of which {100 * cov['raw_zero_share']:.1f}% all-zero)")
            if cov.get("raw_fields"):
                lines.append(f"       largest raw fields:")
                for field_info in cov["raw_fields"][:3]:
                    lines.append(f"         {field_info['field']}: "
                               f"{100 * field_info['file_share']:.1f}% of the bytes, "
                               f"entropy {field_info['entropy_bpb']:.2f} bpb (heuristic)")
    
    # Show byte class breakdown
    for label, key in (("training", "train_totals"), ("held-out", "heldout_totals")):
        totals = report.get(key)
        if totals and totals["bytes"]:
            shares = "  ".join(f"{name} {100 * count / totals['bytes']:.1f}%"
                               for name, count in totals["counts"].items() if count)
            lines.append(f"  {label} bytes: {shares}")
    
    # Add verdict cap reason if present
    if "coverage_cap" in report:
        cap = report["coverage_cap"]
        lines.append(f"  coverage cap: {cap['files_affected']} of {cap['total_files']} {cap['set']} files "
                    f"have one raw read covering >50% (field: {cap['field']})")
    
    totals = report.get("heldout_totals") or report.get("train_totals")
    note = ""
    if report["verdict"] == "ACCEPT" and totals and totals["bytes"]:
        raw = totals["counts"]["bounded"] + totals["counts"]["fixed"]
        note = f" ({100 * raw / totals['bytes']:.1f}% of held-out bytes left uninterpreted)"
    lines.append(f"verdict: {report['verdict']}{note}")
    return "\n".join(lines)


def _session(args) -> int:
    try:
        if args.action == "new":
            current = Session.create(
                DEFAULT_ROOT, args.name, train=args.train, heldout=args.heldout, samples=args.samples,
                hold=args.hold, seed=args.seed, max_attempts=args.attempts)
            print(f"session {args.name}: {len(current.manifest['train'])} training files, "
                  f"{len(current.manifest['heldout'])} held out, {args.attempts} attempts")
        elif args.action == "status":
            current = Session.current()
            state = "finished" if current.finished() else "open"
            print(f"session {current.manifest['name']}: {state}, "
                  f"{current.attempts_used()} of {current.manifest['max_attempts']} attempts used")
        else:
            report = Session.current().finish()
            print(render(report))
            return EXIT[report["verdict"]]
    except (SessionError, OSError) as exc:
        print(f"necro: {exc}", file=sys.stderr)
        return EXIT["ERROR"]
    return 0


def main(argv=None) -> int:
    parser = _Parser(prog="necro", description="Verify a Kaitai Struct schema against binary samples.")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    command = commands.add_parser("verify", help="run the gate")
    command.add_argument("schema", type=Path)
    command.add_argument("--train", type=Path, required=True, help="files the schema author may see")
    command.add_argument("--heldout", type=Path, help="files the schema author never saw")
    command.add_argument("--json", type=Path, help="also write the full report here")
    command.add_argument("--time-limit", type=float, default=Limits.seconds_per_file, help="seconds per file")
    command.add_argument("--memory-limit", type=int, default=Limits.memory_bytes // (1024 * 1024), help="MB")
    session = commands.add_parser("session", help="let an author work on a set of samples")
    actions = session.add_subparsers(dest="action", required=True, parser_class=_Parser)
    new = actions.add_parser("new", help="start a session and make it current")
    new.add_argument("name")
    new.add_argument("--train", type=Path)
    new.add_argument("--heldout", type=Path)
    new.add_argument("--samples", type=Path, help="one folder to split instead of --train and --heldout")
    new.add_argument("--hold", type=int, help="how many of --samples to hold out")
    new.add_argument("--seed", type=int, default=0)
    new.add_argument("--attempts", type=int, default=MAX_ATTEMPTS)
    actions.add_parser("status", help="show the current session")
    actions.add_parser("finish", help="judge the last submission on the held-out files, once")
    app = commands.add_parser("app", help="open the local web app")
    app.add_argument("--port", type=int, default=8731)
    app.add_argument("--no-browser", action="store_true")
    app.add_argument("--judge", action="store_true",
                     help="the judges' version: shipped schemas and recorded runs only, nothing new comes in")
    app.add_argument("--host", default="127.0.0.1", help="address to listen on; anything else needs --judge")
    app.add_argument("--allowed-host", action="append", default=[],
                     help="extra Host header value to accept, such as judges.example.org (repeatable, or comma-separated)")
    args = parser.parse_args(argv)

    if args.command == "session":
        return _session(args)
    if args.command == "app":
        from .app import serve

        if args.host != "127.0.0.1" and not args.judge:
            parser.error("only the judges' version (--judge) may listen on an address other than 127.0.0.1")
        hosts = [name.strip() for item in args.allowed_host for name in item.split(",") if name.strip()]
        serve(port=args.port, open_browser=not args.no_browser, judge=args.judge, host=args.host, hosts=hosts)
        return 0

    limits = Limits(seconds_per_file=args.time_limit, memory_bytes=args.memory_limit * 1024 * 1024)
    report = verify(args.schema, args.train, args.heldout, limits)
    print(render(report))
    if args.json:
        args.json.write_text(json.dumps(report, indent=1), encoding="utf-8")
    return EXIT[report["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
