# SPDX-License-Identifier: Apache-2.0
"""Private entry point. Limit the SDK override to this unittest process."""
import shlex
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


if __name__ == "__main__":
    binary = sys.argv.pop(1)
    sys.path[0] = str(Path.cwd())
    try:
        from neo3.sctesting import node
    except ImportError as exc:
        raise SystemExit(f"Use neo-mamba with neo3.sctesting installed: {exc}") from exc
    # In the pinned SDK NeoGoNode.start tokenizes the command using shlex.
    with patch.object(node, "get_binary_path", return_value=shlex.quote(binary)):
        unittest.main(module=None)
