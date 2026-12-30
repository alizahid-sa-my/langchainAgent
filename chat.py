"""Terminal chat entry point for the product catalog research agent.

Plain input()/print() loop with no frontend. Presents clarification choices
as a numbered list; user selects by typing a number.
"""

import asyncio
import json
import sys
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage

from agent import make_agent
from tools import get_product_details, search_products


def _format_candidates(candidates: List[Dict[str, Any]]) -> str:
    """Format clarification candidates as a numbered list."""
    lines = []
    for i, c in enumerate(candidates, 1):
        lines.append(
            f"{i}. {c['name']} ({c['code']}) — {c['category']}"
        )
    return "\n".join(lines)


async def _run_agent(agent: Any, user_input: str) -> List[Any]:
    """Run the agent with a user message and return resulting messages."""
    result = await agent.ainvoke(
        {"messages": [HumanMessage(content=user_input)]}
    )
    return result.get("messages", [])


def _extract_tool_outputs(messages: List[Any]) -> List[Dict[str, Any]]:
    """Extract ToolMessage outputs from the message list."""
    outputs: List[Dict[str, Any]] = []
    for msg in messages:
        # Tool messages have a 'tool_call_id' attribute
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


def _run_chat() -> None:
    """Run the terminal chat loop."""
    print("Product Catalog Research Agent")
    print("Type your message and press Enter.")
    print("Type 'exit' or 'quit' to end the session.")
    print("-" * 50)

    # Build the agent (model via OpenRouter placeholder config)
    try:
        agent = make_agent()
    except Exception as exc:
        print(f"Failed to build agent: {exc}")
        print("Make sure OPENROUTER_MODEL and OPENROUTER_API_KEY are set.")
        return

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

        # Run the agent
        try:
            messages = asyncio.run(_run_agent(agent, user_input))
        except Exception as exc:
            print(f"Agent error: {exc}")
            continue

        # Extract tool outputs to check for search results
        tool_outputs = _extract_tool_outputs(messages)

        # Print any plain text messages from the model/agent
        for msg in messages:
            msg_type = type(msg).__name__
            if msg_type in ("AIMessage", "SystemMessage"):
                content = getattr(msg, "content", "")
                if content and isinstance(content, str):
                    print(f"\n{content}")
            elif msg_type == "ToolMessage":
                # Tool messages are handled via tool_outputs below
                continue

        # Process search_results from tool outputs
        for out in tool_outputs:
            if out["name"] != "search_products":
                continue

            content = out["content"]

            if isinstance(content, dict):
                status = content.get("status")

                if status == "no_results":
                    print(f"\n{content.get('message', 'No results found.')}")

                elif status == "needs_clarification":
                    message = content.get("message", "Please select:")
                    candidates = content.get("candidates", [])

                    print(f"\n{message}")
                    print(_format_candidates(candidates))
                    print("Enter the number of your choice, or type 'cancel':")

                    try:
                        selection = input("\n> ").strip()
                    except (EOFError, KeyboardInterrupt):
                        print("\nGoodbye!")
                        sys.exit(0)

                    if selection.lower() in ("cancel", "c", "exit", "quit"):
                        print("Search cancelled.")
                        continue

                    try:
                        idx = int(selection) - 1
                        if idx < 0 or idx >= len(candidates):
                            print("Invalid selection. Please try again.")
                            continue
                        chosen = candidates[idx]
                        product_id = chosen["id"]
                    except ValueError:
                        print("Invalid selection. Please enter a number.")
                        continue

                    # Call get_product_details directly for the chosen product
                    print(f"\nFetching details for {chosen['name']}...")
                    try:
                        details = asyncio.run(get_product_details(product_id))
                    except Exception as exc:
                        print(f"Error fetching details: {exc}")
                        continue

                    if details.get("status") == "error":
                        print(f"Error: {details.get('message', 'Unknown error')}")
                    else:
                        product = details.get("product", {})
                        print("\n" + "=" * 50)
                        print(f"Product: {product.get('name')} ({product.get('code')})")
                        print(f"Category: {product.get('category')}")
                        print(f"Price: {product.get('price')} {product.get('currency', '')}")
                        print(f"Stock: {product.get('stock')} {product.get('uom', 'PCS')}")
                        print(f"Description: {product.get('description', 'N/A')}")
                        print("=" * 50)

                elif status == "auto_select":
                    # Auto-select: product details should be in a subsequent
                    # get_product_details call by the model, or we can show
                    # the selected product from the state
                    print("\nProduct auto-selected.")
                    # Look for get_product_details output
                    for o in tool_outputs:
                        if o["name"] == "get_product_details":
                            d = o["content"]
                            if d.get("status") == "success":
                                p = d["product"]
                                print("\n" + "=" * 50)
                                print(f"Product: {p.get('name')} ({p.get('code')})")
                                print(f"Category: {p.get('category')}")
                                print(f"Price: {p.get('price')} {p.get('currency', '')}")
                                print(f"Stock: {p.get('stock')} {p.get('uom', 'PCS')}")
                                print(f"Description: {p.get('description', 'N/A')}")
                                print("=" * 50)

            else:
                # Plain content
                print(f"\n{content}")

        # Print any get_product_details results not already handled
        for out in tool_outputs:
            if out["name"] == "get_product_details":
                d = out["content"]
                if isinstance(d, dict) and d.get("status") == "success":
                    p = d["product"]
                    print("\n" + "=" * 50)
                    print(f"Product: {p.get('name')} ({p.get('code')})")
                    print(f"Category: {p.get('category')}")
                    print(f"Price: {p.get('price')} {p.get('currency', '')}")
                    print(f"Stock: {p.get('stock')} {p.get('uom', 'PCS')}")
                    print(f"Description: {p.get('description', 'N/A')}")
                    print("=" * 50)


if __name__ == "__main__":
    _run_chat()
