from typing import Annotated, Any, Dict, List, Optional, TypedDict

from langgraph.graph.message import add_messages
from .reducer import add_shortlist_items, keep_last_selected

__all__ = ["AgentState"]

AgentState = TypedDict(
    "AgentState",
    {
        "messages": Annotated[list, add_messages],
        "selected_product": Annotated[Optional[Dict[str, Any]], keep_last_selected],
        "shortlist": Annotated[Optional[List[Dict]], add_shortlist_items],
    },
)
