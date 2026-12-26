#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run unchanged neo3.sctesting tests with instruction coverage for one NEF."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile


def read_trace(path: Path, script: bytes) -> tuple[list[dict], set[int]]:
    """One trusted test node per file. A missing or partial write fails the run."""
    with path.open(encoding="utf-8") as lines:
        header = lines.readline()
        if not header.endswith("\n"):
            raise ValueError(f"{path.name}: incomplete header")
        data = json.loads(header)
        if not isinstance(data, dict) or data.get("format") != 1:
            raise ValueError(f"{path.name}: unknown coverage format")
        if data.get("sha256") != hashlib.sha256(script).hexdigest():
            raise ValueError(f"{path.name}: wrong program")
        layout = data.get("layout")
        if not isinstance(layout, list) or not layout:
            raise ValueError(f"{path.name}: missing instruction table")
        starts = set()
        last = -1
        for row in layout:
            if not isinstance(row, dict):
                raise ValueError(f"{path.name}: bad instruction")
            index, op = row.get("offset"), row.get("opcode")
            if (type(index) is not int or not last < index < len(script)
                    or not isinstance(op, str) or not op):
                raise ValueError(f"{path.name}: bad instruction")
            last = index
            starts.add(index)
        if 0 not in starts:
            raise ValueError(f"{path.name}: missing entry at zero")
        hits = set()
        for line in lines:
            if not line.endswith("\n") or not line[:-1].isascii() or not line[:-1].isdigit():
                raise ValueError(f"{path.name}: incomplete or invalid hit")
            offset = int(line)
            if offset not in starts:
                raise ValueError(f"{path.name}: hit outside instruction starts ({offset})")
            hits.add(offset)
    return layout, hits


def summarize(directory: Path, script: bytes, manifest: dict | None = None) -> dict:
    traces = sorted(directory.glob("node-*.jsonl"))
    if not traces:
        raise ValueError("no node trace. Use the instrumented binary and SmartContractTestCase")
    layout, visited = read_trace(traces[0], script)
    for path in traces[1:]:
        table, hits = read_trace(path, script)
        if table != layout:
            raise ValueError(f"{path.name}: inconsistent instruction table")
        visited.update(hits)

    starts = {row["offset"] for row in layout}
    entries = []
    if manifest is not None:
        abi = manifest.get("abi") if isinstance(manifest, dict) else None
        methods = abi.get("methods") if isinstance(abi, dict) else None
        if not isinstance(methods, list):
            raise ValueError("manifest lacks abi.methods")
        for method in methods:
            if not isinstance(method, dict) or not isinstance(method.get("name"), str):
                raise ValueError("bad method in manifest")
            index = method.get("offset")
            if type(index) is not int or index not in starts:
                raise ValueError(f"ABI offset {index!r} is not an instruction in the target")
            entries.append({"name": method["name"], "offset": index, "hit": index in visited})

    return {
        "script_sha256": hashlib.sha256(script).hexdigest(),
        "nodes": len(traces),
        "reached": len(visited),
        "total": len(layout),
        "percent": round(100 * len(visited) / len(layout), 2),
        "entries": entries,
        "instructions": [{**row, "hit": row["offset"] in visited} for row in layout],
    }


def run_tests(node: Path, work: Path, args: list[str], timeout: int) -> int:
    if os.name != "posix":
        raise ValueError("this runner currently needs a POSIX host")
    if not node.is_file() or not os.access(node, os.X_OK):
        raise ValueError(f"expected an executable test node at {node}")
    command = [sys.executable, str(Path(__file__).with_name("run_suite.py")), str(node), *args]
    env = dict(os.environ, NEO_MAMBA_COVER_DIR=str(work))
    # The pinned SDK waits indefinitely for its local RPC startup message.
    # Give the suite and all its node processes a bounded lifetime.
    child = subprocess.Popen(command, env=env, start_new_session=True)
    try:
        return child.wait(timeout=timeout)
    finally:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait()


def show(report: dict) -> None:
    print(f"VM instructions reached: {report['reached']}/{report['total']} "
          f"({report['percent']:.2f}%) across {report['nodes']} test node(s)")
    for row in report["entries"]:
        label = "hit " if row["hit"] else "miss"
        print(f"  {label}  {row['offset']:5d}  {ascii(row['name'])}")
    missing = [row["offset"] for row in report["instructions"] if not row["hit"]]
    if missing:
        more = " …" if len(missing) > 16 else ""
        print("Unreached offsets: " + ", ".join(map(str, missing[:16])) + more)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--nef", required=True, type=Path)
    p.add_argument("--node", type=Path, default=Path("neo-go-cover"))
    p.add_argument("--manifest", type=Path, help="label ABI entry offsets")
    p.add_argument("--json", type=Path, help="write the complete instruction table")
    p.add_argument("--fail-under", type=int, default=0, metavar="PERCENT")
    p.add_argument("--timeout", type=int, default=90, metavar="SECONDS")
    p.add_argument("tests", nargs=argparse.REMAINDER, help="unittest names or discover options")
    args = p.parse_args()
    if not 0 <= args.fail_under <= 100 or args.timeout < 1:
        p.error("expected a threshold from 0 to 100 and a positive timeout")
    if args.json and (args.json.exists() or args.json.is_symlink()):
        p.error("choose a new path for the JSON report")
    try:
        from neo3.contracts.nef import NEF
        script = NEF.from_file(str(args.nef.resolve())).script
        manifest = json.loads(args.manifest.read_text()) if args.manifest else None
        tests = args.tests[1:] if args.tests[:1] == ["--"] else args.tests
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "script.bin").write_bytes(script)
            status = run_tests(args.node.resolve(), work, tests, args.timeout)
            if status:
                print(f"unittest exited with {status}. No report written.", file=sys.stderr)
                return 1
            report = summarize(work, script, manifest)
        show(report)
        if args.json:
            with args.json.open("x", encoding="utf-8") as output:
                json.dump(report, output, indent=2)
                output.write("\n")
        if 100 * report["reached"] < args.fail_under * report["total"]:
            print(f"Below required {args.fail_under}%", file=sys.stderr)
            return 3
        return 0
    except subprocess.TimeoutExpired:
        print("Coverage timed out. Check test node, ports and target NEF.", file=sys.stderr)
        return 2
    except (OSError, ValueError, ImportError) as exc:
        print(f"Cannot measure coverage: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
