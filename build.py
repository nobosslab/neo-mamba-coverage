#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a test-only node in a disposable copy. Never edit the Go module cache."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile

MODULE = "github.com/nspcc-dev/neo-go@v0.124.0"
MODULE_SUM = "h1:Ou8QuhM6lwt6GVZllJZlssovgtA5IdilowKejpXx634="
CONTEXT_SHA = "a53b34456ab8205986878f207daf6f121b403bbd509f5d9047cb3e6bac65f2a3"
HOOK = "\tv.SetIsHardforkEnabled(ic.IsHardforkEnabled)\n"


def install_hook(original: bytes) -> str:
    text = original.decode()
    if hashlib.sha256(original).hexdigest() != CONTEXT_SHA or text.count(HOOK) != 1:
        raise ValueError(f"unrecognized interop/context.go, expected {MODULE}")
    return text.replace(HOOK, HOOK + "\tattachMambaCoverage(v)\n")


def build(dest: Path) -> None:
    dest = dest.resolve()
    here = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.check_output(
            ["go", "mod", "download", "-json", MODULE], cwd=work, text=True
        )
        info = json.loads(result)
        if info["Sum"] != MODULE_SUM:
            raise ValueError(f"unexpected module checksum for {MODULE}")
        # Go forbids build overlays in the module cache. A throwaway copy
        # also keeps a developer's existing checkout completely untouched.
        with ZipFile(info["Zip"]) as src:
            src.extractall(work)
        root = Path(work) / MODULE
        interop = root / "pkg" / "core" / "interop"
        source = interop / "context.go"
        extra = interop / "mamba_cover.go"
        if extra.exists():
            raise ValueError(f"unexpected file {extra}")
        source.write_text(install_hook(source.read_bytes()))
        extra.write_bytes((here / "node" / "mamba_cover.go").read_bytes())
        subprocess.run(
            ["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false",
             "-o", str(dest), "./cli"],
            cwd=root, check=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", type=Path, default=Path("neo-go-cover"))
    build(parser.parse_args().o)
