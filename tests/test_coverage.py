# SPDX-License-Identifier: Apache-2.0
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from build import install_hook
from mamba_coverage import summarize


class TestReports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # PUSHDATA1 1 0x41, RET. Offsets 1 and 2 are operands.
        self.script = b"\x0c\x01\x41\x40"
        self.header = {
            "format": 1,
            "sha256": hashlib.sha256(self.script).hexdigest(),
            "layout": [
                {"offset": 0, "opcode": "PUSHDATA1"},
                {"offset": 3, "opcode": "RET"},
            ],
        }

    def trace(self, body="", name="node-a.jsonl", **changes):
        path = self.root / name
        path.write_text(json.dumps({**self.header, **changes}) + "\n" + body)
        return path

    def test_instruction_count_not_byte_count(self):
        self.trace("0\n0\n")
        report = summarize(self.root, self.script)
        self.assertEqual((1, 2, 50.0), (report["reached"], report["total"], report["percent"]))
        self.assertFalse(report["instructions"][1]["hit"])

    def test_empty_trace_is_zero(self):
        self.trace()
        self.assertEqual(summarize(self.root, self.script)["percent"], 0)

    def test_no_node_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "no node"):
            summarize(self.root, self.script)

    def test_union_across_classes(self):
        self.trace("3\n")
        self.trace("0\n3\n", "node-b.jsonl")
        report = summarize(self.root, self.script)
        self.assertEqual((2, 100.0), (report["nodes"], report["percent"]))

    def test_only_abi_entry_offsets(self):
        self.trace("3\n")
        methods = [{"offset": 0, "name": "a"}, {"offset": 3, "name": "b"}]
        report = summarize(self.root, self.script, {"abi": {"methods": methods}})
        self.assertEqual([False, True], [entry["hit"] for entry in report["entries"]])

    def test_invalid_abi_offset(self):
        self.trace()
        with self.assertRaisesRegex(ValueError, "ABI offset"):
            summarize(self.root, self.script, {"abi": {"methods": [{"offset": 1, "name": "a"}]}})

    def test_wrong_hash(self):
        self.trace()
        with self.assertRaisesRegex(ValueError, "wrong program"):
            summarize(self.root, self.script[::-1])

    def test_bad_hit_or_truncated_line(self):
        for body in ["1\n", "4\n", "-1\n", "0", " \n", "x\n"]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.trace(body)
                summarize(self.root, self.script)

    def test_invalid_headers(self):
        for change in ({"format": 2}, {"layout": []}, {"layout": [{}]},
                       {"layout": self.header["layout"][1:]},
                       {"layout": self.header["layout"] * 2}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.trace(**change)
                summarize(self.root, self.script)

    def test_truncated_header(self):
        self.trace().write_text('{"format":1}')
        with self.assertRaisesRegex(ValueError, "incomplete header"):
            summarize(self.root, self.script)

    def test_inconsistent_nodes(self):
        self.trace()
        other = [{"offset": 0, "opcode": "RET"}]
        self.trace(name="node-b.jsonl", layout=other)
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            summarize(self.root, self.script)

    def test_builder_never_guesses_source_location(self):
        with self.assertRaisesRegex(ValueError, "unrecognized"):
            install_hook(b"package interop\n")
