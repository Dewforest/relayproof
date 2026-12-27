"""Generate, validate and summarize a local RelayProof recording."""

import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .audit import PREFIX, RECORDING, audit, project, read_recording, score, validate


def generate(args):
    from .agents import run
    from .cases import ISSUES, BUILDS
    from .meko import Meko
    from .model import Judge
    from .queue import Queue
    # The answer key is never loaded in this process.
    model = Judge(args.weights)
    with TemporaryDirectory(prefix="", dir=args.temp) as d:
        root = Path(d).resolve()
        server = Meko(args.meko, root)
        db = Queue(root)
        try:
            raw, rows = run(server, model, db, BUILDS, ISSUES)
            data = project(raw, rows, server.version, db.version, args.model_label)
            validate(data)
            return data
        finally:
            server.stop()
            db.close()


def main():
    parser = argparse.ArgumentParser(prog="python -m relayproof")
    modes = parser.add_subparsers(dest="mode", required=True)
    run = modes.add_parser("run", help="Exercise a new local Meko instance and PGlite")
    run.add_argument("--meko", type=Path, required=True)
    run.add_argument("--weights", type=Path, required=True)
    run.add_argument("--model-label", required=True, help="Public display name of the local model")
    run.add_argument("--temp", type=Path, help="Short parent directory for Meko sockets")
    check = modes.add_parser("check", help="Run a trusted importer with a saved regression")
    check.add_argument("service")
    check.add_argument("command", nargs=argparse.REMAINDER)
    for name in ("verify", "audit", "scores"):
        sub = modes.add_parser(name)
        sub.add_argument("recording", type=Path, nargs="?", default=RECORDING)
    args = parser.parse_args()
    if args.mode == "check":
        from .check import run_check
        if not args.command:
            parser.error("Supply an importer command after the service name")
        data = read_recording()
        validate(data)
        receipt = run_check(data, args.service, args.command)
        print(json.dumps(receipt, ensure_ascii=False, indent=2))
        raise SystemExit({"stage": 0, "hold": 2, "review": 3}[receipt["action"]])
    if args.mode == "run":
        with redirect_stdout(sys.stderr):
            data = generate(args)
        print(PREFIX + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";")
    else:
        data = read_recording(args.recording)
        validate(data, execute=args.mode == "verify")
        if args.mode == "scores":
            print("globalThis.RELAY_SCORES=" + json.dumps(score(data), separators=(",", ":")) + ";")
        elif args.mode == "audit":
            print(audit(data))
        else:
            print(f"Verified {len(data['queue'])} queue rows and {len(data['calls'])} MCP calls. All probes reproduced.")


if __name__ == "__main__":
    main()
