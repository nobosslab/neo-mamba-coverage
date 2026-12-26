# SPDX-License-Identifier: Apache-2.0
"""One additional case for the SDK's runtime-log fixture."""
from test_runtime_log import RuntimeLogTest


class EmptyList(RuntimeLogTest):
    async def test_empty(self):
        await self.call("print_list", [[]], return_type=None)
        self.assertEqual(self.runtime_logs, [])
