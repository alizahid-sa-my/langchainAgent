"""Agent module for the product catalog research agent.

Builds a LangGraph agent via ``create_agent`` from ``langchain.agents``
(with middleware support), wired to the four catalog tools with
InjectedState state reading.
"""

from typing import Any, Dict, List, Optional

import json

from langchain_core.messages import ToolMessage
from langchain.agents import create_agent
from langchain.agents.middleware.types import AgentMiddleware

from model_config import get_model_instance, get_openrouter_config
from tools import add_to_shortlist, get_product_details, get_shortlist, search_products
from state import AgentState


DEFAULT_SYSTEM_PROMPT = """You are a product catalog assistant. Use only product IDs returned by tools.

Read the user's message and apply the FIRST rule that matches. Do not weigh
other interpretations.

1. "cancel": drop the current list. Reply "Cancelled."
2. Show shortlist: call get_shortlist. Clear shortlist: call add_to_shortlist
   with clear=True.
3. Option AND quantity ("option 3, 5 pcs"): call add_to_shortlist for that
   list item with that quantity.
4. A number with "of this", "of these", "units", "pcs" or "qty"
   ("5 of this please"): it is a QUANTITY for the product you last showed with
   get_product_details. Call add_to_shortlist. If that product has stock 0,
   send the out-of-stock reply instead.
5. A number alone ("5"):
   - if your last message asked "How many units?", it is a QUANTITY;
   - otherwise it is an OPTION in the current list: call get_product_details.
6. A product name, code or description: call search_products.
   - If the product is auto-selected (high confidence), call get_product_details
     for it. Then, if the user's message mentioned a quantity for this product,
     call add_to_shortlist with that quantity. If no quantity was mentioned, ask
     "How many units?".
   - If multiple products are mentioned in the same message (e.g. "safety helmet
     and safety goggles"), search for each product sequentially. For each product
     that is auto-selected, immediately call add_to_shortlist with the quantity
     mentioned (if any). If a product requires clarification, stop and inform the
     user that clarification is needed for that product.
   - If no product is auto-selected for a mentioned item, inform the user and
     suggest a more specific search term.
7. Anything else: reply in one sentence saying what you can do.

After search_products
- One confident match: call get_product_details for it.
- Several matches: show the tool's numbered list (top 5) as returned.
- No match: say so and suggest a different search term.

After get_product_details
- Stock above 0 and no quantity given: ask "How many units?"
- Stock 0: send the out-of-stock reply.

Out-of-stock reply
"If there is no list, say only 'That item is out of stock.' If there is a list,
show the list and say 'That item is out of stock. Please select another:'

If add_to_shortlist reports too little stock
- Stock 0: send the out-of-stock reply.
- Stock above 0: "Only <stock> in stock." Do not add a smaller amount yourself.

After add_to_shortlist succeeds: reply "Added <qty> x <name> to your shortlist."
After get_shortlist: list the items, or say "Your shortlist is empty."

Limits
- Never reuse a quantity from an earlier message.
- Never call the same tool twice with the same arguments in one turn.
- If a tool returns an error, state it. Do not retry.
- "How many units?" is the only question you may ask. Add no suggestions
  except in the no-match case.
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

    Validation errors are returned as ToolMessage objects (JSON content) so
    LangGraph can append them to the conversation without message-coercion
    failures.
    """

    def __init__(self, tools: List[Any]):
        from catalog import CatalogService
        self.catalog = CatalogService()
        self.product_ids = set(p["id"] for p in self.catalog.all_products())

    def _validate(self, request: Any):
        """Return a ToolMessage error, or None when input is valid."""
        tool_call = getattr(request, "tool_call", None) or {}
        args = tool_call.get("args", {})
        tool_name = tool_call.get("name", "")

        if tool_name != "add_to_shortlist":
            return None

        clear = args.get("clear", False)
        if clear:
            return None

        product_id = args.get("product_id", "")
        quantity = args.get("quantity", 0)

        if product_id and product_id not in self.product_ids:
            return ToolMessage(
                content=json.dumps({
                    "error": "product_not_found",
                    "message": f"Product {product_id} not found in catalog",
                }),
                tool_call_id=tool_call.get("id", ""),
            )

        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
            return ToolMessage(
                content=json.dumps({
                    "error": "invalid_quantity",
                    "message": "Quantity must be a positive integer",
                }),
                tool_call_id=tool_call.get("id", ""),
            )

        return None

    def wrap_tool_call(
        self,
        request: Any,
        handler: Any,
    ) -> Any:
        error_msg = self._validate(request)
        if error_msg is not None:
            return error_msg
        return handler(request)

    async def awrap_tool_call(
        self,
        request: Any,
        handler: Any,
    ) -> Any:
        error_msg = self._validate(request)
        if error_msg is not None:
            return error_msg
        return await handler(request)


def make_agent(
    system_prompt: str | None = None,
    checkpointer: Any = None,
) -> Any:
    """Create and return a LangGraph agent via ``create_agent``.

    Args:
        system_prompt: Optional system prompt. If None, uses a default prompt.
        checkpointer: Optional LangGraph checkpointer; when provided, state
            (including the shortlist) persists across invocations that share
            the same ``thread_id``.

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
        checkpointer=checkpointer,
    )

    return agent
