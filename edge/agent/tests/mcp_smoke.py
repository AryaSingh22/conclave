"""Drive the real stdio server as an MCP host on the isolated devnet."""

import asyncio
import os
import shutil

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run():
    params = StdioServerParameters(
        command=shutil.which("conclave-mcp"),
        env={k: v for k, v in os.environ.items() if k.startswith("CONCLAVE_")},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        tools = {t.name for t in (await session.list_tools()).tools}
        assert tools == {
            "get_budget",
            "quote_report",
            "buy_report",
            "get_receipt",
            "get_channel",
            "use_channel",
        }

        async def call(name, **arguments):
            result = await session.call_tool(name, arguments)
            assert not result.isError, result.content
            return result.structuredContent

        if "CONCLAVE_CHANNEL" in os.environ:
            sequence = int(os.environ["CONCLAVE_UNITS"])
            assert (await call("get_channel"))["sequence"] == sequence
            result = await call(
                "use_channel",
                channel=os.environ["CONCLAVE_CHANNEL"],
                sequence=sequence,
                max_total=80,
            )
            assert result["report"]["observations"] == 24 and result["cumulative"] == 80
            print("PASS stdio channel status and signed replay")
            return

        assert (await call("get_budget"))["windowRemaining"] == 1001
        assert (await call("quote_report"))["accepts"][0]["amount"] == "1000"
        args = {"request_id": "mcp-purchase-0001", "max_total": 1001}
        result = await call("buy_report", **args)
        assert result["report"]["observations"] == 24
        assert (await call("get_receipt", request_id=args["request_id"]))[
            "receipt"
        ] == result["receipt"]
        assert await call("buy_report", **args) == result
        args["request_id"] = "mcp-purchase-0002"
        assert (await session.call_tool("buy_report", args)).isError
        assert (await call("get_budget"))["windowRemaining"] == 0
        print("PASS stdio purchase, receipt, replay and exhausted budget")


asyncio.run(run())
