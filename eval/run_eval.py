#!/usr/bin/env python3
"""Eval runner for the product catalog research agent.

Loads queries from eval/queries.json, runs each through the
search_products tool (direct call for determinism) or through the
full LangGraph agent (LLM routing), analyzes the response against
the expected product ID, and prints pass/fail results to the
terminal.

Tuning is controlled via CLI flags; defaults read from tools module
constants (_CONFIDENCE_THRESHOLD, _TOP_K_CLARIFICATION).
"""
from pathlib import Path
import argparse
import json
import sys
import warnings

# Ensure langchainAgent package is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_core._api.deprecation import LangChainPendingDeprecationWarning  # noqa: E402
warnings.filterwarnings("ignore", category=LangChainPendingDeprecationWarning)

from langgraph.types import Command  # noqa: E402

import tools  # noqa: E402; must import after path setup so we can monkeypatch

# Agent imports (real model if API key is set, else placeholder)
from agent import make_agent  # noqa: E402
from model_config import get_model_instance  # noqa: E402


def load_queries(path: Path) -> list[dict]:
    """Load the eval query set from the given JSON path."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    # Normalise to list
    if isinstance(data, dict):
        data = [data]
    return data


def _extract_tool_outputs(messages: list) -> list[dict]:
    """Extract ToolMessage contents from a message list.

    Mirrors chat.py's _extract_tool_outputs but returns parsed dicts.
    """
    outputs: list[dict] = []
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


def run_one_direct(query: str, expected_id: str, threshold: float, top_k: int) -> dict:
    """Execute a single query via the search_products tool directly.

    Tuning overrides (threshold / top_k) are applied per-query and
    restored afterwards.
    """
    # Save originals and apply overrides
    orig_threshold = tools._CONFIDENCE_THRESHOLD
    orig_top_k = tools._TOP_K_CLARIFICATION
    tools._CONFIDENCE_THRESHOLD = threshold
    tools._TOP_K_CLARIFICATION = top_k

    try:
        result = tools.search_products(query, tool_call_id="eval-runner")
    finally:
        # Restore originals
        tools._CONFIDENCE_THRESHOLD = orig_threshold
        tools._TOP_K_CLARIFICATION = orig_top_k

    # Did we get a LangGraph Command or a plain dict?
    if isinstance(result, Command):
        msgs = result.update.get("messages", [])
        selected = result.update.get("selected_product", {})
        status = "auto_select"
        selected_id = selected.get("id", "")
        selected_conf = selected.get("confidence", None)
        return {
            "query": query,
            "expected_id": expected_id,
            "pass": selected_id == expected_id,
            "status": status,
            "selected_id": selected_id,
            "selected_conf": selected_conf,
            "candidate_ids": [],
            "reason": (
                f"auto-selected {selected_id} instead of {expected_id}"
                if selected_id != expected_id
                else f"auto-selected {selected_id} (confidence {selected_conf})"
            ),
        }

    # Plain dict return
    status = result.get("status", "unknown")
    if status == "auto_select":
        product = result.get("product", {})
        selected_id = product.get("id", "")
        selected_conf = product.get("confidence", result.get("confidence", None))
        return {
            "query": query,
            "expected_id": expected_id,
            "pass": selected_id == expected_id,
            "status": status,
            "selected_id": selected_id,
            "selected_conf": selected_conf,
            "candidate_ids": [],
            "reason": (
                f"auto-selected {selected_id} instead of {expected_id}"
                if selected_id != expected_id
                else f"auto-selected {selected_id} (confidence {selected_conf})"
            ),
        }
    elif status == "needs_clarification":
        candidates = result.get("candidates", [])
        candidate_ids = [c.get("id", "") for c in candidates]
        candidate_confs = [c.get("confidence", None) for c in candidates]

        # Pass only if expected is top candidate and not tied with runner-up
        passed = False
        reason = ""
        if candidate_ids and candidate_ids[0] == expected_id:
            if len(candidates) == 1:
                passed = True
                reason = f"expected {expected_id} is sole candidate"
            elif candidate_confs[0] is not None and candidate_confs[1] is not None:
                if candidate_confs[0] != candidate_confs[1]:
                    passed = True
                    reason = (
                        f"expected {expected_id} is top candidate "
                        f"(conf {candidate_confs[0]} vs runner-up {candidate_confs[1]})"
                    )
                else:
                    passed = False
                    reason = (
                        f"expected {expected_id} is top candidate but tied with runner-up "
                        f"(both conf {candidate_confs[0]})"
                    )
            else:
                passed = False
                reason = (
                    f"expected {expected_id} is top candidate but confidence unavailable for tie-break"
                )
        else:
            pos = candidate_ids.index(expected_id) if expected_id in candidate_ids else -1
            if pos >= 0:
                reason = (
                    f"expected {expected_id} found at position {pos + 1} "
                    f"(not top), conf={candidate_confs[pos] if candidate_confs[pos] is not None else 'n/a'}"
                )
            else:
                reason = f"expected {expected_id} NOT among {len(candidates)} candidates"

        return {
            "query": query,
            "expected_id": expected_id,
            "pass": passed,
            "status": status,
            "selected_id": candidate_ids[0] if candidate_ids else None,
            "candidate_ids": candidate_ids,
            "candidate_confs": candidate_confs,
            "reason": reason,
        }
    elif status == "no_results":
        return {
            "query": query,
            "expected_id": expected_id,
            "pass": False,
            "status": status,
            "selected_id": None,
            "candidate_ids": [],
            "reason": "no results found",
        }
    else:
        return {
            "query": query,
            "expected_id": expected_id,
            "pass": False,
            "status": status,
            "selected_id": None,
            "candidate_ids": [],
            "reason": f"unknown status: {status}",
        }


def run_one_agent(query: str, expected_id: str, agent=None, loop=None) -> dict:
    """Execute a single query through the full LangGraph agent.

    The agent routes to search_products first, then may call
    get_product_details for auto_select, or present clarification
    choices for needs_clarification. We analyse the message outputs
    to determine pass/fail.
    """
    # Use provided agent or build one (real model if OPENROUTER_API_KEY is set, else placeholder)
    if agent is None:
        try:
            agent = make_agent()
        except Exception as exc:
            return {
                "query": query,
                "expected_id": expected_id,
                "pass": False,
                "status": "error",
                "selected_id": None,
                "candidate_ids": [],
                "reason": f"failed to build agent: {exc}",
            }

    # Run the agent (ainvoke is async). Use the provided persistent event
    # loop instead of asyncio.run() to avoid "Event loop is closed" on
    # Windows when invoking the agent repeatedly in a loop.
    from langchain_core.messages import HumanMessage
    try:
        result = loop.run_until_complete(
            agent.ainvoke({"messages": [HumanMessage(content=query)]})
        )
    except Exception as exc:
        return {
            "query": query,
            "expected_id": expected_id,
            "pass": False,
            "status": "error",
            "selected_id": None,
            "candidate_ids": [],
            "reason": f"agent invocation error: {exc}",
        }

    # Extract tool outputs from the message list
    tool_outputs = _extract_tool_outputs(result.get("messages", []))

    # Collect the relevant tool outputs
    search_result = None
    product_result = None
    for out in tool_outputs:
        if out["name"] == "search_products":
            # content is the JSON dict from the ToolMessage
            search_result = out["content"]
        elif out["name"] == "get_product_details":
            product_result = out["content"]

    # Analyse
    if search_result is not None:
        status = search_result.get("status")
        if status == "auto_select":
            product = search_result.get("product", {})
            selected_id = product.get("id", "")
            selected_conf = product.get("confidence", None)
            # Also check get_product_details output if present
            if product_result and isinstance(product_result, dict) and product_result.get("status") == "success":
                selected_id = product_result.get("product", {}).get("id", selected_id)
            return {
                "query": query,
                "expected_id": expected_id,
                "pass": selected_id == expected_id,
                "status": status,
                "selected_id": selected_id,
                "selected_conf": selected_conf,
                "candidate_ids": [],
                "reason": (
                    f"agent auto-selected {selected_id} instead of {expected_id}"
                    if selected_id != expected_id
                    else f"agent auto-selected {selected_id} (confidence {selected_conf})"
                ),
            }
        elif status == "needs_clarification":
            candidates = search_result.get("candidates", [])
            candidate_ids = [c.get("id", "") for c in candidates]
            candidate_confs = [c.get("confidence", None) for c in candidates]
            # Check get_product_details too for the expected product
            if product_result and isinstance(product_result, dict) and product_result.get("status") == "success":
                pid = product_result.get("product", {}).get("id", "")
                if pid == expected_id:
                    candidate_ids.insert(0, expected_id)  # ensure it's marked as found
                    candidate_confs.insert(0, None)  # no conf from product details

            # Pass only if expected is top candidate and not tied with runner-up
            passed = False
            reason = ""
            if candidate_ids and candidate_ids[0] == expected_id:
                if len(candidates) == 1:
                    passed = True
                    reason = f"expected {expected_id} is sole candidate"
                elif candidate_confs[0] is not None and candidate_confs[1] is not None:
                    if candidate_confs[0] != candidate_confs[1]:
                        passed = True
                        reason = (
                            f"expected {expected_id} is top candidate "
                            f"(conf {candidate_confs[0]} vs runner-up {candidate_confs[1]})"
                        )
                    else:
                        passed = False
                        reason = (
                            f"expected {expected_id} is top candidate but tied with runner-up "
                            f"(both conf {candidate_confs[0]})"
                        )
                else:
                    passed = False
                    reason = (
                        f"expected {expected_id} is top candidate but confidence unavailable for tie-break"
                    )
            else:
                pos = candidate_ids.index(expected_id) if expected_id in candidate_ids else -1
                if pos >= 0:
                    reason = (
                        f"expected {expected_id} found at position {pos + 1} "
                        f"(not top), conf={candidate_confs[pos] if candidate_confs[pos] is not None else 'n/a'}"
                    )
                else:
                    reason = f"expected {expected_id} NOT among {len(candidates)} candidates"

            return {
                "query": query,
                "expected_id": expected_id,
                "pass": passed,
                "status": status,
                "selected_id": candidate_ids[0] if candidate_ids else None,
                "candidate_ids": candidate_ids,
                "candidate_confs": candidate_confs,
                "reason": reason,
            }
        elif status == "no_results":
            return {
                "query": query,
                "expected_id": expected_id,
                "pass": False,
                "status": status,
                "selected_id": None,
                "candidate_ids": [],
                "reason": "agent reported no results",
            }
        else:
            return {
                "query": query,
                "expected_id": expected_id,
                "pass": False,
                "status": status,
                "selected_id": None,
                "candidate_ids": [],
                "reason": f"agent search unexpected status: {status}",
            }
    else:
        # No search_products tool output — agent may have responded with plain text
        return {
            "query": query,
            "expected_id": expected_id,
            "pass": False,
            "status": "no_search_output",
            "selected_id": None,
            "candidate_ids": [],
            "reason": "no search_products tool output in agent response",
        }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run eval queries against the product catalog search tool"
    )
    parser.add_argument(
        "--queries",
        default="eval/queries.json",
        help="Path to queries JSON file (relative to repo root or absolute)",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.7,
        help="Confidence threshold for auto_select (default: 0.7)",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Top K candidates for needs_clarification (default: 5)",
    )
    parser.add_argument(
        "--use-agent",
        action="store_true",
        default=False,
        help="Run through the full LangGraph agent instead of direct tool call",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        default=False,
        help="Print per-query details including reason on failures",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Optional path to write JSON results to (for CI integration)",
    )
    args = parser.parse_args(argv)

    # Resolve queries path relative to repo root (langchainAgent parent)
    repo_root = Path(__file__).resolve().parent.parent
    queries_path = repo_root / args.queries if not Path(args.queries).is_absolute() else Path(args.queries)

    if not queries_path.is_file():
        print(f"ERROR: queries file not found: {queries_path}", file=sys.stderr)
        sys.exit(1)

    # Warm up the embedding index once (needed by search_products)
    print(f" warming embedding index ...", end="", file=sys.stderr)
    tools.services._ensure_index()
    print(" done", file=sys.stderr)

    queries = load_queries(queries_path)
    print(f"\nRunning {len(queries)} eval queries …")
    print(f"Tuning: threshold={args.threshold}, top_k={args.top_k}")
    if args.use_agent:
        print("Mode: full LangGraph agent (LLM routing)")
        # Build the agent once before the loop
        try:
            agent = make_agent()
        except Exception as exc:
            print(f"ERROR: failed to build agent: {exc}", file=sys.stderr)
            sys.exit(1)
    else:
        print("Mode: direct search_products tool call")
        agent = None
    print("=" * 70)

    # Persistent event loop for agent invocations; avoids "Event loop is
    # closed" on Windows when asyncio.run() is called repeatedly.
    import asyncio
    if args.use_agent:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    else:
        loop = None

    results = []
    for i, entry in enumerate(queries, 1):
        q = entry["query"]
        expected = entry["expected_id"]

        if args.use_agent:
            details = run_one_agent(q, expected, agent, loop)
        else:
            details = run_one_direct(q, expected, args.threshold, args.top_k)
        results.append(details)

        icon = "PASS" if details["pass"] else "FAIL"
        label = f"[{icon}] {q!r}"
        if args.verbose or not details["pass"]:
            print(label)
            extra = f"  expected={expected}, got={details['selected_id'] or ','.join(details['candidate_ids'])}"
            extra += f", status={details['status']}"
            confs = details.get("candidate_confs", [])
            if confs:
                id_conf_pairs = [
                    f"{cid}({c})" for cid, c in zip(details.get("candidate_ids", []), confs)
                ]
                extra += f" | candidates: {', '.join(id_conf_pairs)}"
            if details["reason"]:
                extra += f" — {details['reason']}"
            print(extra)
        else:
            print(label)

    # Summary
    passed = sum(1 for r in results if r["pass"])
    failed = len(results) - passed
    print("=" * 70)
    print(f"Summary: {passed}/{len(results)} passed, {failed} failed")

    # Write JSON output if requested
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"total": len(results), "passed": passed, "failed": failed, "results": results}, f, indent=2)
        print(f"\nJSON results written to {out_path}")

    # Exit code: 0 if all passed, 1 otherwise
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()