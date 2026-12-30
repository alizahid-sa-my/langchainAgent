"""Terminal chat entry point for the product catalog research agent.

Plain input()/print() loop with no frontend. Presents clarification choices
as a numbered list; user selects by typing a number.
"""

import asyncio
import json
import sys
import warnings
from typing import Any, Dict, List, Optional, Set

from langchain_core._api.deprecation import LangChainPendingDeprecationWarning
warnings.filterwarnings("ignore", category=LangChainPendingDeprecationWarning)

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver

from agent import make_agent
import services

# Load the embedding index once at startup so the SentenceTransformer model
# is ready before any user interaction (instead of on the first search).
print("Loading embedding index at startup ...", end=" ", flush=True)
svc = services._ensure_index()
print(f"done ({svc.get('n_products', 0)} products indexed)")


def _format_candidates(candidates: List[Dict[str, Any]]) -> str:
    """Format clarification candidates as a numbered list."""
    lines = []
    for i, c in enumerate(candidates, 1):
        lines.append(
            f"{i}. {c['name']} ({c['code']}) [{c['id']}] — {c['category']}"
        )
    return "\n".join(lines)


async def _run_agent(
    agent: Any,
    user_input: str,
    config: Optional[Dict[str, Any]] = None,
) -> List[Any]:
    """Run the agent with a user message and return this turn's messages.

    With a checkpointer the result holds the full accumulated conversation,
    so slice to the messages produced after the last HumanMessage. Otherwise
    stale tool results from earlier turns get reprocessed on every turn.
    """
    config = dict(config or {})
    config["recursion_limit"] = 25  # hard stop if the model loops on tool calls
    result = await agent.ainvoke(
        {"messages": [HumanMessage(content=user_input)]},
        config=config,
    )
    messages = result.get("messages", [])
    last_human = None
    for i, m in enumerate(messages):
        if getattr(m, "type", None) == "human":
            last_human = i
    if last_human is not None:
        messages = messages[last_human + 1:]
    return messages


def _extract_tool_outputs(messages: List[Any]) -> List[Dict[str, Any]]:
    """Extract ToolMessage outputs from the message list."""
    outputs: List[Dict[str, Any]] = []
    for msg in messages:
        tool_call_id = getattr(msg, "tool_call_id", None)
        name = getattr(msg, "name", None)
        if tool_call_id and name:
            content = msg.content if hasattr(msg, "content") else str(msg)
            try:
                parsed = json.loads(content) if isinstance(content, str) else content
                outputs.append({"name": name, "content": parsed})
            except (json.JSONDecodeError, TypeError):
                outputs.append({"name": name, "content": content})
    return outputs


def _print_product_details(product: Dict[str, Any]) -> None:
    print("\n" + "=" * 50)
    print(f"Product: {product.get('name')} ({product.get('code')})")
    print(f"Category: {product.get('category')}")
    print(f"Price: {product.get('price')} {product.get('currency', '')}")
    print(f"Stock: {product.get('stock')} {product.get('uom', 'PCS')}")
    print(f"Description: {product.get('description', 'N/A')}")
    print("=" * 50)


def _print_turn_outputs(
    messages: List[Any],
    tool_outputs: List[Dict[str, Any]],
    printed_ids: Set[str],
) -> None:
    """Print model text and get_product_details blocks for one turn.

    Skips the model's own clarification list when a search tool returned
    needs_clarification (chat.py renders that UI itself), and de-duplicates
    get_product_details blocks by product id.
    """
    has_clarification = any(
        o["name"] == "search_products"
        and isinstance(o["content"], dict)
        and o["content"].get("status") == "needs_clarification"
        for o in tool_outputs
    )
    for msg in messages:
        msg_type = type(msg).__name__
        if msg_type in ("AIMessage", "SystemMessage"):
            content = getattr(msg, "content", "")
            if content and isinstance(content, str) and not has_clarification:
                print(f"\n{content}")
        elif msg_type == "ToolMessage":
            continue

    for out in tool_outputs:
        if out["name"] != "get_product_details":
            continue
        d = out["content"]
        if isinstance(d, dict) and d.get("status") == "success":
            product = d["product"]
            pid = product.get("id")
            if pid in printed_ids:
                continue
            printed_ids.add(pid)
            _print_product_details(product)


def _run_chat() -> None:
    """Run the terminal chat loop."""
    print("Product Catalog Research Agent")
    print("Type your message and press Enter.")
    print("Type 'exit' or 'quit' to end the session.")
    print("-" * 50)

    # Build the agent with a checkpointer so state (shortlist, etc.) persists
    # across turns via a stable thread_id.
    try:
        checkpointer = MemorySaver()
        agent = make_agent(checkpointer=checkpointer)
    except Exception as exc:
        print(f"Failed to build agent: {exc}")
        print("Make sure OPENROUTER_MODEL and OPENROUTER_API_KEY are set.")
        return

    # Single event loop reused across all agent invocations; avoids
    # "Event loop is closed" on Windows when asyncio.run() is called
    # repeatedly inside a loop.
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    config = {"configurable": {"thread_id": "chat-session"}}

    while True:
        try:
            user_input = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue

        if user_input.lower() in ("exit", "quit", "bye"):
            print("Goodbye!")
            break

        pending_input: Optional[str] = user_input

        # Inner loop sends the current message to the agent and, when the
        # agent triggers a clarification, prompts the user and sends the
        # resolved selection back to the agent as the next user message.
        while pending_input is not None:
            try:
                messages = loop.run_until_complete(
                    _run_agent(agent, pending_input, config)
                )
            except Exception as exc:
                print(f"Agent error: {exc}")
                break

            tool_outputs = _extract_tool_outputs(messages)
            printed_ids: Set[str] = set()
            _print_turn_outputs(messages, tool_outputs, printed_ids)

            clarification = next(
                (
                    o for o in tool_outputs
                    if o["name"] == "search_products"
                    and isinstance(o["content"], dict)
                    and o["content"].get("status") == "needs_clarification"
                ),
                None,
            )
            if clarification is None:
                pending_input = None
                continue

            content = clarification["content"]
            candidates = content.get("candidates", [])
            print(f"\n{content.get('message', 'Please select:')}")
            print(_format_candidates(candidates))
            print("Enter the number of your choice, or type 'cancel':")

            try:
                selection = input("\n> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nGoodbye!")
                sys.exit(0)

            if selection.lower() in ("cancel", "c", "exit", "quit"):
                print("Search cancelled.")
                pending_input = None
                continue

            try:
                idx = int(selection) - 1
                if idx < 0 or idx >= len(candidates):
                    print("Invalid selection. Please try again.")
                    pending_input = None
                    continue
                chosen = candidates[idx]
            except ValueError:
                print("Invalid selection. Please enter a number.")
                pending_input = None
                continue

            # Send the selection back to the agent so the agent owns the
            # lookup (it calls get_product_details or other tools itself).
            pending_input = (
                f"I select option {idx + 1}: {chosen['name']} ({chosen['code']})"
            )


if __name__ == "__main__":
    _run_chat()
