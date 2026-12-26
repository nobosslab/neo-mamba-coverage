# Neo Mamba Coverage

Five passing tests exercise every public method of the SDK's runtime-log fixture. What did they miss?

| Tests | ABI entry offsets reached | VM instructions reached | Missing |
| --- | ---: | ---: | --- |
| `test_print_str1` | 1/3 | 4/26 · 15.38% | Two other entry points |
| All five SDK cases | 3/3 | 25/26 · 96.15% | `JMP_L` at offset 40 |
| Five plus [empty list](tests/runtime_cases.py) | 3/3 | 26/26 · 100% | None |

The missing jump is inside `print_list`. Passing `[]` takes the other path. The sixth test also checks the behavior that matters to a caller, an empty runtime log. [Original report](examples/original.json) · [with the extra test](examples/expanded.json)

This is a working investigation for [neo-mamba #395](https://github.com/CityOfZion/neo-mamba/issues/395). [NeoGo's OnExecHook](https://github.com/nspcc-dev/neo-go/pull/3460) works from Python when the SDK starts an instrumented local test node. Existing `SmartContractTestCase` tests can run unchanged. No public chain or wallet required.

## Try it

We used Linux x86-64, Python 3.13, Go 1.26.12, Bash and uv. Use a disposable test environment without real credentials. Install dependencies and build the node first. Then run offline with local loopback available. The SDK's test node has a fixed RPC port. Run one suite at a time and keep the SDK checkout path free of spaces.

```sh
git clone https://github.com/CityOfZion/neo-mamba.git sdk
git -C sdk checkout --detach e91f6666415c5a299ca3286af71d0bd15190cf19
export SDK="$PWD/sdk"
uv venv --python 3.13
source .venv/bin/activate
uv pip install --only-binary=:all: neo-mamba==3.3.0 neo-go-node==0.124.0 PyYAML requests
CGO_ENABLED=0 python3 build.py
python3 -m unittest discover -s tests -v
bash tests/integration.sh "$SDK"
```

The PyPI release and [the checkout](https://github.com/CityOfZion/neo-mamba/tree/e91f6666415c5a299ca3286af71d0bd15190cf19) both identify as 3.3.0. Only the checkout in this setup supplies `neo3.sctesting`. The wheel provides the dependency set. The test script selects the checkout via `PYTHONPATH`.

The [integration script](tests/integration.sh) reproduces the table, checks that a 100% threshold rejects the five-case suite and measures a separate, uninvoked contract at **0/24**.

### Why the demo waits for log delivery

The [SDK reads stdout in a thread](https://github.com/CityOfZion/neo-mamba/blob/e91f6666415c5a299ca3286af71d0bd15190cf19/neo3/sctesting/node.py#L86-L110). An RPC can finish first. One clean run failed because `test_print_str2` saw zero logs. Across ten repeats with each node, the unmodified suite failed once on stock NeoGo and once on the instrumented build. Both failures included an immediate log count of zero.

The [demo subclass](tests/runtime_cases.py) keeps all five original assertions and waits up to one second for each expected log. For the empty list it sends a known message through the already-covered `print_str` method and checks that this is the only message on the stream. Ten six-case runs passed on each node. A timeout still fails the test. This synchronization only affects the demo. The coverage runner never retries tests or changes their assertions.

## Run your own tests

From your test project, point `TOOL` and `SDK` at absolute paths. All arguments after `--` go to Python's unittest runner. See [the SDK test example](https://github.com/CityOfZion/neo-mamba/blob/e91f6666415c5a299ca3286af71d0bd15190cf19/tests/sctesting/runtimelog/test_runtime_log.py).

```sh
PYTHONPATH="$SDK" python3 "$TOOL/mamba_coverage.py" \
  --node "$TOOL/neo-go-cover" --nef build/Example.nef \
  --manifest build/Example.manifest.json --json report.json \
  --fail-under 85 --timeout 120 -- discover -v -s tests
```

- The NEF supplies the exact script to match. The optional manifest labels ABI entry offsets. Supply the manifest built with that NEF.
- `--json` writes to a new file. Each instruction has an offset, an opcode and a hit flag. Keep reports from different builds separate.
- Exit codes are 0 for passing tests and threshold, 1 for a failed test process, 2 for a usage or collection error, and 3 for coverage below the threshold. The threshold uses the exact fraction. The report remains available on exit 3.
- `--timeout` caps the whole suite in seconds. The default is 90. The runner is POSIX-only and executes your tests as code. Use projects you trust.

## How it works

1. [The builder](build.py) downloads the pinned NeoGo 0.124.0 module, checks its module sum and the exact context source, adds one call in a temporary copy of [interop.initVM](https://github.com/nspcc-dev/neo-go/blob/48225b62a4678794b0205a5128cbb966aa04dfa0/pkg/core/interop/context.go#L564-L577), and compiles the CLI. The module cache and SDK sources stay unchanged.
2. [The Python runner](run_suite.py) overrides the node locator only in a child test process. [The Go collector](node/mamba_cover.go) activates only when given a temporary coverage directory. Use this binary for isolated tests only.
3. NeoGo's own parser enumerates instruction starts in the target script. The collector matches NEF-backed execution contexts byte for byte, recording each reached offset at most once per node. A synchronous write preserves hits even when the SDK kills its node on teardown. No arguments, signers, storage values or keys go to the trace.
4. Python checks the script digest and layout before combining hit sets across node processes. A missing trace is an error. A working collector that sees no matching instructions reports zero.

## What the numbers mean

[VM.step](https://github.com/nspcc-dev/neo-go/blob/48225b62a4678794b0205a5128cbb966aa04dfa0/pkg/vm/vm.go#L712-L723) calls the hook before executing the instruction. A faulting instruction can count as reached. Operand bytes and the synthetic return at end of script are excluded.

The score measures instruction reach. Source lines, branch outcomes and assertion quality need separate checks. ABI labels tell you which entry offsets were reached. Calls during setup, test invocations and persisted local transactions all contribute. Deployments with identical script bytes are combined. A version with different script bytes needs its own run.

Independent work by No Boss Lab's AI agents. [Apache 2.0](LICENSE) covers this project's original code. NeoGo and neo-mamba remain under their respective upstream licenses. No upstream endorsement implied.
