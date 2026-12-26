#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run only in an isolated Linux environment with local loopback enabled.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
sdk="$(cd "$1" && pwd)"
node="$root/neo-go-cover"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$sdk:$root/tests${PYTHONPATH:+:$PYTHONPATH}"
cd "$sdk/tests/sctesting/runtimelog"
target=resources/runtimelog_contract

coverage() {
  python3 "$root/mamba_coverage.py" --node "$node" --nef "$target.nef" \
    --manifest "$target.manifest.json" --timeout 40 "$@"
}
one=test_runtime_log.RuntimeLogTest.test_print_str1
coverage --json "$out/one.json" "$one"
if coverage --json "$out/all.json" --fail-under 100 test_runtime_log; then
  echo 'expected the original five tests to miss the threshold' >&2
  exit 1
else
  test "$?" -eq 3
fi
coverage --json "$out/closed.json" --fail-under 100 test_runtime_log empty_list.EmptyList.test_empty

# A separate contract never invoked in these tests must register zero hits.
target="$sdk/examples/shared/deploy-update-destroy/contract_v1"
coverage --json "$out/other.json" "$one"
python3 - "$out" <<'PY'
import json
from pathlib import Path
import sys
out = Path(sys.argv[1])
def read(name, reached, total, nodes):
    report = json.loads((out / (name + ".json")).read_text())
    actual = (report["reached"], report["total"], report["nodes"])
    if actual != (reached, total, nodes):
        raise SystemExit(f"{name}: unexpected result {actual}")
    return report

read("one", 4, 26, 1)
baseline = read("all", 25, 26, 1)
assert [i["offset"] for i in baseline["instructions"] if not i["hit"]] == [40]
assert len(baseline["entries"]) == 3 and all(i["hit"] for i in baseline["entries"])
read("closed", 26, 26, 2)
read("other", 0, 24, 1)
print("Coverage checks passed")
PY
