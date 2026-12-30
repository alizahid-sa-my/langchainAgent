from typing import Annotated, Any, Dict, List, Optional

import json
from langgraph.types import Command
from langchain_core.messages import ToolMessage
from langchain_core.tools import InjectedToolCallId

from catalog import CatalogService, ProductNotFound
from catalog.service import _tokenize
import services

try:
    from langgraph.prebuilt import InjectedState
except ImportError:
    class InjectedState:
        def __init__(self, field: Optional[str] = None):
            self.field = field


_MAX_DESCRIPTION_LEN = 200


def _normalize_code_text(text: str) -> str:
    """Lowercase, trim, and fold dash variants (en/em dash) into ASCII hyphens."""
    return (
        text.strip().lower()
        .replace("\u2013", "-")  # en dash
        .replace("\u2014", "-")  # em dash
    )


def _find_code_products(query: str, svc: CatalogService) -> List[Dict[str, Any]]:
    """Find products whose catalog code appears in the query as a whole token.

    The query is split on whitespace; a token counts as a code mention when it
    equals a catalog code after normalization (case and dash variants folded).
    Whole-token matching prevents one code (FST-HB-M12X50) from matching inside
    a longer code (FST-HB-M12X50-HD) in the same query.
    """
    code_index: Dict[str, Dict[str, Any]] = {}
    for product in svc.all_products():
        code = _normalize_code_text(product.get("code", ""))
        if code and code not in code_index:
            code_index[code] = product

    matches: List[Dict[str, Any]] = []
    for token in _normalize_code_text(query).split():
        product = code_index.get(token)
        if product and product not in matches:
            matches.append(product)
    return matches


def _truncate_description(description: str) -> str:
    """Truncate product description to a fixed width, appending '...'."""
    if description is None:
        return ""
    if len(description) <= _MAX_DESCRIPTION_LEN:
        return description
    return description[: _MAX_DESCRIPTION_LEN] + "..."


def _product_summary(product: Dict[str, Any]) -> Dict[str, Any]:
    """Compact search result: no price/stock, truncated description."""
    summary = {k: v for k, v in product.items() if k not in ("price", "stock")}
    summary["description"] = _truncate_description(product.get("description", ""))
    return summary


_CONFIDENCE_THRESHOLD = 0.7
_TOP_K_CLARIFICATION = 5


def _compute_semantic_scores(query_vec, name_vecs, desc_vecs):
    """Compute max cosine similarity per product between query and (name, desc) vectors."""
    scores = []
    for i in range(name_vecs.shape[0]):
        sim_name = services.cosine_sim(query_vec, name_vecs[i])
        sim_desc = services.cosine_sim(query_vec, desc_vecs[i])
        scores.append(max(sim_name, sim_desc))
    return scores


def _get_exact_match_bonus(query: str, product: Dict[str, Any]) -> float:
    """Return +1.0 if query is exact substring of product name or code."""
    q = query.lower()
    if q in product["name"].lower() or q in product["code"].lower():
        return 1.0
    return 0.0


def search_products(
    query: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
) -> Dict[str, Any]:
    """Hybrid search: semantic + keyword with bonuses and confidence threshold."""
    services._ensure_index()

    svc = CatalogService()

    # 0. Direct code lookup: if the query mentions a catalog code, bypass scoring
    code_products = _find_code_products(query, svc)
    if code_products:
        # If multiple products share the same code, the code is ambiguous ->
        # fall through to the normal scoring pipeline.
        distinct_codes = {_normalize_code_text(p["code"]) for p in code_products}
        if len(code_products) == 1 or len(distinct_codes) > 1:
            if len(code_products) == 1:
                product = code_products[0]
                summary = _product_summary(product)
                return Command(
                    update={
                        "selected_product": summary,
                        "messages": [
                            ToolMessage(
                                content=json.dumps({
                                    "status": "auto_select",
                                    "product": summary,
                                }),
                                tool_call_id=tool_call_id,
                            )
                        ],
                    }
                )
            # Multiple distinct codes in the query -> needs_clarification
            candidates = [
                {
                    "id": p["id"],
                    "name": p["name"],
                    "code": p["code"],
                    "category": p["category"],
                    "description": _truncate_description(p.get("description", "")),
                }
                for p in code_products[:_TOP_K_CLARIFICATION]
            ]
            return {
                "status": "needs_clarification",
                "query": query,
                "candidates": candidates,
                "message": f"Found {len(candidates)} products matching codes in your query. Please select one by number:",
            }
        # else: ambiguous code (same code, multiple products) -> normal pipeline below

    all_products = svc.all_products()

    # 1. Semantic ranking - get top 10
    query_vec = services.embed_query(query)
    semantic_scores = _compute_semantic_scores(query_vec, services._name_vecs, services._desc_vecs)

    semantic_indices = sorted(
        range(len(semantic_scores)),
        key=lambda i: -semantic_scores[i]
    )[:10]
    semantic_candidates = {all_products[i]["id"]: semantic_scores[i] for i in semantic_indices}

    # 2. Keyword ranking: take results from CatalogService.search() and score
    #    each row with the CatalogService's own _KeywordIndex formula so the
    #    confidence calc has a numeric signal instead of a bare rank.
    #    (svc.search() ranks rows by this exact score but does not return it.)
    keyword_results = svc.search(query, limit=10)
    q_norm = query.strip().lower()
    q_tokens = set(_tokenize(q_norm))
    keyword_scores: Dict[str, float] = {}
    for product in keyword_results:
        pid = product["id"]
        # Same scoring as catalog.service._KeywordIndex.lookup:
        #   overlap/len(q_tokens) + 1.0 if q in name+code haystack + 0.5 if it starts with q
        haystack = f'{product["name"]} {product["code"]}'.lower()
        tokens = set(_tokenize(f'{product["name"]} {product["code"]} {product["description"]}'))
        overlap = len(q_tokens & tokens) if q_tokens else 0
        score = (overlap / len(q_tokens)) if q_tokens else 0.0
        if q_norm and q_norm in haystack:
            score += 1.0
        if q_norm and haystack.startswith(q_norm):
            score += 0.5
        # Normalize the CatalogService score (range 0..2.5) into 0..1
        keyword_scores[pid] = round(min(score / 2.0, 1.0), 4)

    # 3. Merge: union of semantic and keyword candidates
    candidate_ids = set(semantic_candidates.keys()) | set(keyword_scores.keys())

    product_scores: Dict[str, Dict[str, Any]] = {}

    for pid in candidate_ids:
        product = svc.get_product(pid)
        sem_score = round(semantic_candidates.get(pid, 0.0), 4)
        kw_score = round(keyword_scores.get(pid, 0.0), 4)
        exact_bonus = _get_exact_match_bonus(query, product)

        # Overlap bonus: +0.05 if product appears in both semantic top-10 and keyword results
        overlap_bonus = 1.0 if pid in semantic_candidates and pid in keyword_scores else 0.0

        # Top keyword result gets bonuses to break ties between near-identical matches
        is_top_keyword = keyword_results and keyword_results[0]["id"] == pid

        # Normalized confidence score (0-1 range, capped at 1.0)
        # Weights: semantic 0.5, keyword 0.3, exact_match 0.15, overlap 0.05
        # plus a flat 0.1 bonus for the top keyword result
        exact_weight = 0.15
        top_kw_bonus = 0.1 if is_top_keyword else 0.0

        confidence = (
            0.5 * sem_score +
            0.3 * kw_score +
            exact_weight * exact_bonus +
            0.05 * overlap_bonus +
            top_kw_bonus
        )
        confidence = round(min(confidence, 1.0), 4)

        product_scores[pid] = {
            "product": product,
            "semantic_score": sem_score,
            "keyword_score": kw_score,
            "exact_match_bonus": exact_bonus,
            "overlap_bonus": overlap_bonus,
            "confidence": confidence,
        }

    # Sort by confidence descending
    sorted_products = sorted(
        product_scores.values(), key=lambda x: -x["confidence"]
    )

    # 4. Determine behavior based on confidence threshold
    high_confidence = [p for p in sorted_products if p["confidence"] >= _CONFIDENCE_THRESHOLD]

    if len(high_confidence) == 1:
        selected = high_confidence[0]
        product = selected["product"]
        summary = _product_summary(product)
        return Command(
            update={
                "selected_product": summary,
                "messages": [
                    ToolMessage(
                        content=json.dumps({
                            "status": "auto_select",
                            "product": summary,
                        }),
                        tool_call_id=tool_call_id,
                    )
                ],
            }
        )

    elif len(high_confidence) > 1:
        # Multiple products above threshold - auto-select if top-1 is clearly better
        if sorted_products[0]["confidence"] - sorted_products[1]["confidence"] >= 0.05:
            selected = sorted_products[0]
            product = selected["product"]
            summary = _product_summary(product)
            return Command(
                update={
                    "selected_product": summary,
                    "messages": [
                        ToolMessage(
                            content=json.dumps({
                                "status": "auto_select",
                                "product": summary,
                            }),
                            tool_call_id=tool_call_id,
                        )
                    ],
                }
            )
        top = sorted_products[:_TOP_K_CLARIFICATION]
        candidates = [
            {
                "id": p["product"]["id"],
                "name": p["product"]["name"],
                "code": p["product"]["code"],
                "category": p["product"]["category"],
                "description": _truncate_description(p["product"].get("description", "")),
                "confidence": p["confidence"],
            }
            for p in top
        ]
        return {
            "status": "needs_clarification",
            "query": query,
            "candidates": candidates,
            "message": f"Found {len(top)} products matching your query. Please select one by number:",
        }

    elif sorted_products:
        max_conf = sorted_products[0]["confidence"]
        if max_conf < 0.25:
            # Effectively no meaningful results
            return {
                "status": "no_results",
                "query": query,
                "message": f"No products found for '{query}'. Try different keywords or browse categories: {', '.join(svc.list_categories())}",
            }
        top = sorted_products[:_TOP_K_CLARIFICATION]
        candidates = [
            {
                "id": p["product"]["id"],
                "name": p["product"]["name"],
                "code": p["product"]["code"],
                "category": p["product"]["category"],
                "description": _truncate_description(p["product"].get("description", "")),
                "confidence": p["confidence"],
            }
            for p in top
        ]
        return {
            "status": "needs_clarification",
            "query": query,
            "candidates": candidates,
            "message": f"Found {len(top)} products matching your query (below confidence threshold). Please select one by number:",
        }

    else:
        # No results at all
        return {
            "status": "no_results",
            "query": query,
            "message": f"No products found for '{query}'. Try different keywords or browse categories: {', '.join(svc.list_categories())}",
        }


def add_to_shortlist(
    product_id: Optional[str] = None,
    quantity: Optional[int] = None,
    clear: bool = False,
    state: Annotated[Optional[Dict[str, Any]], InjectedState()] = None,
    tool_call_id: Annotated[str, InjectedToolCallId] = "",
) -> Any:
    """Add a product to the shortlist with stock validation, or clear the shortlist.

    Add mode (default): validates
    - product_id exists in the catalog
    - quantity is a positive integer
    - requested quantity does not exceed available catalog stock
      (stock minus the quantity already shortlisted for this product)

    On success returns a ``Command(update={"shortlist": new_items})`` that
    LangGraph processes through the ``add_shortlist_items`` reducer (appends
    the item, merging quantities for the same id).

    Clear mode (``clear=True``): returns a ``Command(update={"shortlist":
    {"__replace__": True}})``; the reducer clears the shortlist and resets
    it to empty.

    On error returns a ``Dict[str, Any]`` with an ``error`` key and the
    shortlist is unchanged (existing quantities are maintained).
    """
    svc = CatalogService()

    # 0. Clear mode: reset the shortlist via the reducer's __replace__ signal
    if clear:
        return Command(
            update={
                "shortlist": {"__replace__": True},
                "messages": [
                    ToolMessage(
                        content=json.dumps({
                            "status": "success",
                            "message": "Shortlist cleared",
                        }),
                        tool_call_id=tool_call_id,
                    )
                ],
            }
        )

    # 1. Validate product_id provided
    if not product_id:
        return {
            "error": "missing_product_id",
            "message": "product_id is required (or pass clear=True to clear the shortlist)",
        }

    # 2. Validate quantity provided and > 0
    if not isinstance(quantity, int) or quantity <= 0:
        return {
            "error": "invalid_quantity",
            "message": "Quantity must be a positive integer (or pass clear=True to clear the shortlist)",
        }

    # 3. Validate product exists
    try:
        product = svc.get_product(product_id)
    except ProductNotFound:
        return {
            "error": "product_not_found",
            "message": f"Product {product_id} not found in catalog",
        }

    # 3. Read current shortlist from injected state (may be None)
    shortlist: List[Dict[str, Any]] = []
    if isinstance(state, dict):
        shortlist = state.get("shortlist") or []

    # 4. Quantity of this product already in the shortlist
    current_qty = next(
        (item.get("quantity", 0) for item in shortlist if item.get("id") == product_id),
        0,
    )

    # 5. Available stock = product stock - already shortlisted quantity
    available = product.get("stock", 0) - current_qty

    # 6. Requested quantity above available stock -> error, shortlist unchanged
    if quantity > available:
        return {
            "error": "not_enough_stock",
            "message": (
                f"Not enough stock for {product['name']} — "
                f"{available} available, {quantity} requested"
            ),
            "product_id": product_id,
            "available": available,
            "requested": quantity,
            "current_shortlist_quantity": current_qty,
        }

    # 7. Build the new item; the reducer merges quantities for the same id
    new_item = {"id": product_id, "name": product["name"], "quantity": quantity}

    # 8. Return Command routed through the add_shortlist_items reducer,
    #    with a ToolMessage so the message history stays consistent
    return Command(
        update={
            "shortlist": [new_item],
            "messages": [
                ToolMessage(
                    content=json.dumps({
                        "status": "success",
                        "message": f"Added {quantity} x {product['name']} to shortlist",
                        "item": new_item,
                    }),
                    tool_call_id=tool_call_id,
                )
            ],
        }
    )


async def get_product_details(product_id: str) -> Dict[str, Any]:
    """Get details for a single product by id.

    Returns the full product record on success, or an error dict if not found.
    Description is truncated to a fixed width.
    """
    svc = CatalogService()
    try:
        product = svc.get_product(product_id)
        # Return a copy with truncated description
        product_copy = dict(product)
        product_copy["description"] = _truncate_description(product.get("description", ""))
        return {
            "status": "success",
            "product": product_copy,
        }
    except ProductNotFound:
        return {
            "status": "error",
            "error": "product_not_found",
            "message": f"Product {product_id} not found in catalog",
        }


def get_shortlist(
    state: Annotated[Optional[Dict[str, Any]], InjectedState()] = None,
) -> Dict[str, Any]:
    """Return the current shortlist with merged quantities.

    Each item is enriched with code, price, currency, uom and description
    from the catalog so callers (and the model) can display full details.
    """
    shortlist: List[Dict[str, Any]] = []
    if isinstance(state, dict):
        shortlist = state.get("shortlist") or []

    svc = CatalogService()
    items = []
    for item in shortlist:
        try:
            product = svc.get_product(item["id"])
            items.append({
                "id": item["id"],
                "code": product.get("code"),
                "name": product.get("name") or item.get("name"),
                "category": product.get("category"),
                "price": product.get("price"),
                "currency": product.get("currency", ""),
                "description": product.get("description", ""),
                "quantity": item.get("quantity", 0),
                "uom": product.get("uom", "PCS"),
            })
        except ProductNotFound:
            items.append(item)

    return {
        "status": "success",
        "items": items,
        "total_items": len(items),
    }
