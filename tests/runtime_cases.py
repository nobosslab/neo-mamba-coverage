# SPDX-License-Identifier: Apache-2.0
"""Fixture-specific synchronization. Never imported by the coverage runner."""
import asyncio
import test_runtime_log as sdk


async def wait_for_message(node, last_message=None):
    """The node's stdout reader can finish after the RPC has returned."""
    async def arrived():
        while not node.runtime_logs or (
            last_message is not None and node.runtime_logs[-1].msg != last_message
        ):
            await asyncio.sleep(0.001)
    await asyncio.wait_for(arrived(), timeout=1.0)


class Logged(sdk.RuntimeLogTest):
    """Keep the original five SDK assertions. Each case expects one log."""

    @classmethod
    async def call(cls, *args, **kwargs):
        result = await super().call(*args, **kwargs)
        await wait_for_message(cls.node)
        return result


class EmptyList(sdk.RuntimeLogTest):
    async def test_empty(self):
        await self.call("print_list", [[]], return_type=None)
        # A subsequent message on the same stdout stream is a barrier.
        # Check the whole sequence, so a delayed log cannot masquerade as none.
        marker = "after-empty-list"
        await self.call("print_str", [marker], return_type=None)
        await wait_for_message(self.node, marker)
        self.assertEqual([(log.contract, log.msg) for log in self.runtime_logs],
                         [(self.contract_hash, marker)])
