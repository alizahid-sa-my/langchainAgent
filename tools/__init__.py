from typing import Annotated, Any, Dict, List, Optional

from langgraph.types import Command

from catalog import CatalogService, ProductNotFound

try:
    from langgraph.prebuilt import InjectedState
except ImportError:
    # Fallback sentinel when langgraph.prebuilt is unavailable (e.g. version
    # mismatch). Marks parameters that receive injected graph state from
    # LangGraph; the real injection is provided by langgraph's tool_node when
    # the full prebuilt stack is functional.
    class InjectedState:
        def __init__(self, field: Optional[str] = None):
            self.field = field


def add_to_shortlist(
    product_id: str,
    quantity: int,
    state: Annotated[Optional[Dict[str, Any]], InjectedState()] = None,
) -> Any:
    """Add a product to the shortlist with stock validation.

    Validates:
    - product_id exists in the catalog
    - quantity is a positive integer
    - requested quantity does not exceed available catalog stock
      (stock minus the quantity already shortlisted for this product)

    On success returns a ``Command(update={"shortlist": new_items})`` that
    LangGraph processes through the ``add_shortlist_items`` reducer (appends
    the item, merging quantities for the same id).

    On error returns a ``Dict[str, Any]`` with an ``error`` key and the
    shortlist is unchanged (existing quantities are maintained).
    """
    svc = CatalogService()

    # 1. Validate product exists
    try:
        product = svc.get_product(product_id)
    except ProductNotFound:
        return {
            "error": "product_not_found",
            "message": f"Product {product_id} not found in catalog",
        }

    # 2. Validate quantity > 0
    if not isinstance(quantity, int) or quantity <= 0:
        return {
            "error": "invalid_quantity",
            "message": "Quantity must be a positive integer",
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

    # 8. Return Command routed through the add_shortlist_items reducer
    return Command(update={"shortlist": [new_item]})


def search_products(query: str) -> Dict[str, Any]:
    """Search the product catalog."""
    raise NotImplementedError


async def get_product_details(product_id: str) -> Dict[str, Any]:
    """Get details for a single product by id."""
    raise NotImplementedError


def get_shortlist() -> List[Dict[str, Any]]:
    """Return the current shortlist."""
    raise NotImplementedError
