# Proposal

## Why

The product catalog data layer (`CatalogService` + `data/products.json`) exists as a pure-Python module used in-process as a read-only API. A LangChain-based research agent is needed on top of it to perform hybrid semantic+keyword search, maintain user-selected shortlist state across turns, and expose a controlled tool interface — without modifying the catalog module itself and without exposing it over HTTP.

## What Changes

- Pin `langchain==1.0.4` and `langgraph==1.0.3` plus `sentence-transformers` in `langchainAgent/requirements.txt`.
- Add `langchainAgent/state/` defining `AgentState` with `messages`, `selected_product`, and `shortlist` plus a custom `add_shortlist_items` reducer.
- Add `langchainAgent/tools/` exposing four tool stubs: `search_products`, `get_product_details`, `add_to_shortlist`, `get_shortlist`.
- Add `langchainAgent/services/` owning startup embedding generation from `CatalogService.all_products()`: each product's `name` and `description` embedded separately with `sentence-transformers` `all-MiniLM-L6-v2` (384-dim), held in memory.
- Keep `product-catalog-kit/catalog/service.py` and `data/products.json` untouched; `CatalogService` is consumed as a read-only third-party API via `all_products()`, `search()`, `get_product()`, `list_categories()`.
- LLM provider for `create_agent` is decided later (OpenRouter key to be provided); stub code does not call a model yet.

## Capabilities

### New Capabilities

- `catalog-agent`: A LangChain agent layer (in `langchainAgent/`) wrapping `CatalogService`, providing hybrid semantic+keyword search with disambiguation/clarification flow, shortlist state management with a custom reducer, and graceful error handling for missing products and invalid quantities.

### Modified Capabilities

(none — no existing specs are changing)

## Impact

- New dependencies: `langchain==1.0.4`, `langgraph==1.0.3`, `sentence-transformers` (and torch).
- New subpackage `langchainAgent/` with `state/`, `tools/`, `agent/`, `services/` modules next to `product-catalog-kit/`.
- Catalog data layer (`products.json`, `service.py`) remains unchanged.
- No HTTP server; everything stays in-process.
