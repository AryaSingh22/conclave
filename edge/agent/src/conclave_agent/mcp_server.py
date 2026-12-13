"""stdio-only tools. The model cannot choose a key, endpoint or recipient."""

from typing import Any

from mcp.server.fastmcp import FastMCP
from pydantic import StrictInt

from .client import Agent


def main():
    agent = Agent.from_env()
    server = FastMCP("Conclave local payments")

    @server.tool()
    def get_budget() -> dict[str, Any]:
        """Read delegated funds, remaining window and automatic limits in uusdc."""
        return agent.budget()

    @server.tool()
    def quote_report() -> dict[str, Any]:
        """Inspect the report price and fee in uusdc without spending."""
        return agent.quote()

    @server.tool()
    def buy_report(request_id: str, max_total: StrictInt) -> dict[str, Any]:
        """Pay at most max_total uusdc including fee. Use a unique UUID per purchase and reuse it on all retries."""
        return agent.buy(request_id, max_total)

    @server.tool()
    def get_receipt(request_id: str) -> dict[str, Any]:
        """Check purchase status by original request ID without spending."""
        return agent.receipt(request_id)

    @server.tool()
    def get_channel() -> dict[str, Any]:
        """Read the configured prepaid report channel, rate and latest cumulative sequence."""
        return agent.channel()

    @server.tool()
    def use_channel(
        channel: str, sequence: StrictInt, max_total: StrictInt
    ) -> dict[str, Any]:
        """Authorize cumulative usage in uusdc. Start at 1, increment by one per report, repeat the same sequence on retry."""
        return agent.use(channel, sequence, max_total)

    @server.tool()
    def discover_providers(service: str) -> dict[str, Any]:
        """List approved providers of an exact service without requesting prices."""
        return agent.discover(service)

    @server.tool()
    def request_quotes(
        service: str, request_id: str, max_total: StrictInt
    ) -> dict[str, Any]:
        """Compare private offers under the fee-inclusive budget. No payment. Keep the chosen signed offer intact."""
        return agent.quotes(service, request_id, max_total)

    @server.tool()
    def accept_quote(offer: dict[str, Any], max_total: StrictInt) -> dict[str, Any]:
        """Pay exactly one signed offer. Retry with the same offer and request ID after an interruption."""
        return agent.accept(offer, max_total)

    @server.tool()
    def provider_reputation(sigil: str) -> dict[str, Any]:
        """Read native Sigil reputation and separate local delivery outcomes."""
        return agent.reputation(sigil)

    @server.tool()
    def verify_delivery(request_id: str) -> dict[str, Any]:
        """Recheck a confirmed purchase against the configured node without spending."""
        return agent.verify_delivery(request_id)

    server.run(transport="stdio")
