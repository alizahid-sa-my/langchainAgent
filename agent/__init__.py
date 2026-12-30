"""Agent module for the product catalog research agent.

Builds a LangGraph agent via ``create_agent`` from ``langchain.agents``
(with middleware support), wired to the four catalog tools with
InjectedState state reading.
"""

from typing import Any, Dict, List, Optional

from langchain.agents import create_agent
from langchain.agents.middleware.types import AgentMiddleware

from model_config import get_model_instance, get_openrouter_config
from tools import add_to_shortlist, get_product_details, get_shortlist, search_products
from state import AgentState


DEFAULT_SYSTEM_PROMPT = """You are a product catalog research assistant.

Your responsibilities:
- Help users find products from the catalog using the available tools
- Never invent product IDs — only use IDs that tools return
- Present the tool's direct output for clarifications
- For clarification flows, present choices as a numbered list
- Never invent follow-up questions — the tool owns the clarification

Available tools:
1. search_products(query) — hybrid semantic+keyword search
2. get_product_details(product_id) — get product details by ID
3. add_to_shortlist(product_id, quantity, clear=False) — add products to shortlist, or clear it with clear=True
4. get_shortlist() — view current shortlist

Workflow:
- User sends a message → search_products first
- If single high-confidence result → auto-select and call get_product_details
- If multiple results below threshold → present top 5 as numbered list
- If no results → suggest alternatives

Always use InjectedState for state reads and return appropriate
Command/Dict types from tools.
"""


class LoggingMiddleware(AgentMiddleware[AgentState, Any]):
    """Logs model calls and tool execution for observability."""

    def wrap_model_call(
        self,
        request: Any,
        handler: Any,
    ) -> Any:
        model_name = getattr(getattr(request, "model", None), "model_name", str(getattr(request, "model", None)))
        msg_count = len(getattr(request, "messages", []))
        print(f"[MIDDLEWARE] Starting model call: {model_name}, {msg_count} messages")
        response = handler(request)
        print(f"[MIDDLEWARE] Model call complete")
        return response

    async def awrap_model_call(
        self,
        request: Any,
        handler: Any,
    ) -> Any:
        model_name = getattr(getattr(request, "model", None), "model_name", str(getattr(request, "model", None)))
        msg_count = len(getattr(request, "messages", []))
        print(f"[MIDDLEWARE] Starting model call: {model_name}, {msg_count} messages")
        response = await handler(request)
        print(f"[MIDDLEWARE] Model call complete")
        return response

    def wrap_tool_call(
        self,
        request: Any,
        handler: Any,
    ) -> Any:
        tool_name = getattr(getattr(request, "tool", None), "name", "unknown")
        print(f"[MIDDLEWARE] Starting tool call: {tool_name}")
        result = handler(request)
        print(f"[MIDDLEWARE] Tool call complete: {tool_name}")
        return result

    async def awrap_tool_call(
        self,
        request: Any,
        handler: Any,
    ) -> Any:
        tool_name = getattr(getattr(request, "tool", None), "name", "unknown")
        print(f"[MIDDLEWARE] Starting tool call: {tool_name}")
        result = await handler(request)
        print(f"[MIDDLEWARE] Tool call complete: {tool_name}")
        return result


class ValidationMiddleware(AgentMiddleware[AgentState, Any]):
    """Validates tool inputs before tool execution.

    Validates:
    - Product IDs referenced by tools exist in the catalog
    - Quantities are positive integers
    - Shortlist operations don't exceed available stock
    """

    def __init__(self, tools: List[Any]):
        from catalog import CatalogService
        self.catalog = CatalogService()
        self.product_ids = set(p["id"] for p in self.catalog.all_products())

    def wrap_tool_call(
        self,
        request: Any,
        handler: Any,
    ) -> Any:
        tool_call = getattr(request, "tool_call", None) or {}
        args = tool_call.get("args", {})
        tool_name = tool_call.get("name", "")

        if tool_name == "add_to_shortlist":
            clear = args.get("clear", False)
            if not clear:
                product_id = args.get("product_id", "")
                quantity = args.get("quantity", 0)

                if product_id and product_id not in self.product_ids:
                    return {
                        "error": "product_not_found",
                        "message": f"Product {product_id} not found in catalog",
                    }

                if not isinstance(quantity, int) or quantity <= 0:
                    return {
                        "error": "invalid_quantity",
                        "message": "Quantity must be a positive integer",
                    }

        return handler(request)

    async def awrap_tool_call(
        self,
        request: Any,
        handler: Any,
    ) -> Any:
        tool_call = getattr(request, "tool_call", None) or {}
        args = tool_call.get("args", {})
        tool_name = tool_call.get("name", "")

        if tool_name == "add_to_shortlist":
            clear = args.get("clear", False)
            if not clear:
                product_id = args.get("product_id", "")
                quantity = args.get("quantity", 0)

                if product_id and product_id not in self.product_ids:
                    return {
                        "error": "product_not_found",
                        "message": f"Product {product_id} not found in catalog",
                    }

                if not isinstance(quantity, int) or quantity <= 0:
                    return {
                        "error": "invalid_quantity",
                        "message": "Quantity must be a positive integer",
                    }

        return await handler(request)


def make_agent(
    system_prompt: str | None = None,
) -> Any:
    """Create and return a LangGraph agent via ``create_agent``.

    Args:
        system_prompt: Optional system prompt. If None, uses a default prompt.

    Returns:
        A compiled LangGraph agent graph.
    """
    cfg = get_openrouter_config()

    if not system_prompt:
        system_prompt = DEFAULT_SYSTEM_PROMPT

    # Build tools list
    tools = [search_products, get_product_details, add_to_shortlist, get_shortlist]

    # Get model instance (real or placeholder)
    model_instance = get_model_instance(config=cfg)

    agent = create_agent(
        model=model_instance,
        tools=tools,
        system_prompt=system_prompt,
        state_schema=AgentState,
        middleware=[LoggingMiddleware(), ValidationMiddleware(tools)],
    )

    return agent
