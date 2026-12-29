from typing import Any, Dict, List, Optional

REPLACE_KEY = "__replace__"


def add_shortlist_items(
    current: Optional[List[Dict[str, Any]]],
    action: Any,
) -> List[Dict[str, Any]]:
    """Custom reducer for the shortlist state field.

    Accepts one action shape:
    - a list of item dicts: appends each item, summing ``quantity`` when an
      item with the same ``id`` is already present
    - a single item dict: treated as a one-item list
    - a dict with ``__replace__ == True``: clears the shortlist and resets it,
      optionally applying ``items`` carried on the same dict afterwards
    """
    shortlist: Dict[str, Dict[str, Any]] = {}
    if current:
        for item in current:
            shortlist[item["id"]] = dict(item)

    if isinstance(action, dict) and action.get(REPLACE_KEY):
        shortlist = {}
        incoming = action.get("items") or []
    elif isinstance(action, dict):
        incoming = [action]
    else:
        incoming = list(action or [])

    for item in incoming:
        item = dict(item)
        pid = item["id"]
        if pid in shortlist:
            shortlist[pid]["quantity"] = (
                shortlist[pid].get("quantity", 0) + item.get("quantity", 0)
            )
        else:
            shortlist[pid] = item

    return list(shortlist.values())
