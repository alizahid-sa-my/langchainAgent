from typing import Annotated, Any, Dict, List, Optional, TypedDict

from langgraph.graph.message import add_messages
from .reducer import add_shortlist_items

__all__ = ["AgentState"]

AgentState = TypedDict(
    "AgentState",
    {
        "messages": Annotated[list, add_messages],
        "selected_product": Optional[Dict[str, Any]],
        "shortlist": Annotated[Optional[List[Dict]], add_shortlist_items],
    },
)
