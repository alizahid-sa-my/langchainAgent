from typing import Any, Dict, List


def search_products(query: str) -> Dict[str, Any]:
    """Search the product catalog."""
    raise NotImplementedError


async def get_product_details(product_id: str) -> Dict[str, Any]:
    """Get details for a single product by id."""
    raise NotImplementedError


def add_to_shortlist(product_id: str, quantity: int) -> Dict[str, Any]:
    """Add a product to the shortlist."""
    raise NotImplementedError


def get_shortlist() -> List[Dict[str, Any]]:
    """Return the current shortlist."""
    raise NotImplementedError
