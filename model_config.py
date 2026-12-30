"""Placeholder chat model for testing without an API key.

When OPENROUTER_API_KEY is not set, this provides a minimal model
that allows the agent to build but produces predictable responses
for testing tool calls and flow logic.
"""

from typing import Any, Dict, List, Optional

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class PlaceholderChatModel(BaseChatModel):
    """A placeholder model that echoes tool calls for testing.

    When no API key is available, this model allows the agent to build
    and simulates basic tool calling behavior for flow verification.
    """

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Generate a response by echoing the last user message as tool call."""
        # Find the last human message
        user_content = ""
        for msg in reversed(messages):
            if msg.type == "human":
                user_content = msg.content
                break

        # Simulate a tool call to search_products
        tool_call = {
            "name": "search_products",
            "args": {"query": user_content},
            "id": "call_1",
            "type": "tool_call",
        }

        ai_msg = AIMessage(
            content="",
            tool_calls=[tool_call],
        )
        generation = ChatGeneration(message=ai_msg)
        return ChatResult(generations=[generation])

    @property
    def _llm_type(self) -> str:
        return "placeholder"

    @property
    def model_name(self) -> str:
        return "placeholder"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "PlaceholderChatModel":
        """Accept tool binding; placeholder ignores tools and simulates calls."""
        return self


def get_model_instance(model: str | None = None, config: Dict[str, Any] | None = None) -> BaseChatModel:
    """Get a model instance for the agent.

    Args:
        model: Model identifier string (unused in placeholder mode).
        config: OpenRouter config dict.

    Returns:
        A BaseChatModel instance (real or placeholder).
    """
    if config is None:
        config = {}

    # Check if we have a real API key
    api_key = config.get("api_key") or config.get("OPENROUTER_API_KEY")
    if api_key and api_key != "unset":
        # Try to use real model with OpenRouter
        try:
            from langchain_openai import ChatOpenAI
            base_url = config.get("base_url", "https://openrouter.ai/api/v1")
            model_name = config.get("model", "anthropic/claude-3-haiku-20240307")
            return ChatOpenAI(
                model=model_name,
                base_url=base_url,
                api_key=api_key,
                temperature=0,
            )
        except ImportError:
            # langchain_openai not installed, fall back to placeholder
            pass
        except Exception:
            # Any other error, fall back to placeholder
            pass

    # Placeholder mode
    return PlaceholderChatModel()


def _load_dotenv() -> None:
    """Load key=value pairs from a .env file into os.environ.

    Searches the project root (parent of this module) and this directory.
    Existing environment variables are NOT overwritten.
    """
    import os
    from pathlib import Path

    here = Path(__file__).resolve().parent
    candidates = [here.parent / ".env", here / ".env"]

    for path in candidates:
        if not path.is_file():
            continue
        try:
            for raw_line in path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
        except OSError:
            pass
        break


def get_openrouter_config() -> Dict[str, Any]:
    """Get OpenRouter configuration from environment and fallback files.

    Returns:
        Dictionary with base_url, model, and api_key keys.
    """
    import os

    _load_dotenv()

    cfg: Dict[str, Any] = {
        "base_url": "https://openrouter.ai/api/v1",
        "model": os.getenv("OPENROUTER_MODEL", "openrouter/free"),
        "api_key": os.getenv("OPENROUTER_API_KEY"),
    }

    # Check fallback file
    fallback_path = os.getenv("OPENROUTER_KEY_FILE", ".openrouter_key")
    if cfg["api_key"] is None:
        try:
            with open(fallback_path, "r") as f:
                cfg["api_key"] = f.read().strip()
        except FileNotFoundError:
            cfg["api_key"] = None

    return cfg
