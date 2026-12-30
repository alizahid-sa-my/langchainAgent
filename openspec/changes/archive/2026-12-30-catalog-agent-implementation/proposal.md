# Proposal

## Why

The base backend exists — pinned dependencies, `AgentState` with the `add_shortlist_items` reducer, the four tool stubs, and the in-memory embedding index — but the agent is not wired: the tools raise `NotImplementedError`, there is no `create_agent` instance, no prompt, and no way to chat with it. This change turns the base backend into a working LangChain agent that can research the product catalog from a terminal.

## What Changes

- Build one LangChain agent using `create_agent` from `langchain.agents` with a system prompt governing tool selection and response behaviour.
- Implement `search_products` as hybrid search: semantic ranking from the in-memory embedding index merged with the keyword ranking from `CatalogService.search()`; default confidence threshold 0.7; search results include compact product summaries (description truncated to 200 chars, no price/stock displayed at search stage).
- Implement the tool-return flow: high-confidence match → return `get_product_details` information to the user; multiple ambiguous matches below threshold → return choices and ask the user to select (the tool's direct return, not model output); once selected, return the chosen product's details; no results → friendly message with alternatives.
- Implement `get_product_details`, `add_to_shortlist`, and `get_shortlist` tool behaviour; `add_to_shortlist` also supports a `clear` option that resets the shortlist via a replace signal; state with a custom reducer is already present.
- Add at least one middleware wrapping the model call, and at least one genuinely async tool.
- Add a terminal chat entry point (no frontend).
- Configure the model through OpenRouter (placeholder config for now; key provided later).
- Keep everything in memory (no database) and keep `product-catalog-kit` untouched. General statements are passed directly to `search_products` (a dedicated product-extraction step is deferred).

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `catalog-agent`: adds agent construction via `create_agent`, system-prompt behaviour, hybrid search using `CatalogService` keyword ranking, the tool-return/ clarification flow, middleware, terminal chat interface, and OpenRouter model configuration; the product-extraction step is deferred.

## Impact

- `langchainAgent/` modules: `tools/`, `agent/`, and a new terminal chat entry point; existing `state/` and `services/` reused.
- New dependency: model client for OpenRouter (e.g. `langchain-openai` or an equivalent OpenAI-compatible client), added to `langchainAgent/requirements.txt`.
- `product-catalog-kit/catalog/service.py` and `data/products.json` remain unchanged; `CatalogService` is used read-only via its public API.
- No HTTP server; the agent runs in-process and is driven from the terminal.
