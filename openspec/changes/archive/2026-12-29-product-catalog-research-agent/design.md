# Design

## Context

The product catalog research agent builds on `CatalogService` from `product-catalog-kit`, consumed in-process as a read-only API — no HTTP server, no modifications to `catalog/service.py` or `data/products.json`. Everything lives in the new `langchainAgent/` subpackage next to `product-catalog-kit/`. The old `product-catalog-api` change (FastAPI HTTP server) was deleted; this plan keeps CatalogService as-is.

## Goals / Non-Goals

**Goals:**
- Pin `langchain==1.0.4`, `langgraph==1.0.3`, `sentence-transformers` in `langchainAgent/requirements.txt` for reproducible agent runtime.
- On startup, read every product via `CatalogService.all_products()` and embed each product's `name` and `description` separately into two in-memory vector sets (384-dim each via `all-MiniLM-L6-v2`), ready for `search_products`.
- Expose four tool stubs named `search_products`, `get_product_details`, `add_to_shortlist`, and `get_shortlist` in `langchainAgent/tools/`.
- Define `AgentState` with `messages`, `selected_product`, and `shortlist` plus a custom `add_shortlist_items` reducer.
- Keep `product-catalog-kit` internals unmodified; no LLM calls in this base stage (OpenRouter key provided later).

**Non-Goals:**
- Hybrid search scoring formula, confidence thresholds, clarification flow.
- Full agent conversation flow or `create_agent` wiring (to be defined later).
- Any modifications to `product-catalog-kit` internals or HTTP exposure.

## Decisions

### 1. Dependencies pinned via langchainAgent/requirements.txt
Exact versions `langchain==1.0.4` and `langgraph==1.0.3` plus `sentence-transformers` for embeddings. The LLM provider package (`langchain-openai`, `langchain-anthropic`, or OpenRouter adapter) is deferred until the agent wiring stage.

### 2. Startup embedding index
At process start the index populates from `CatalogService.all_products()` using `sentence-transformers` `all-MiniLM-L6-v2` (384-dim). Two index entries per product: one embedding for `name`, one for `description`. Held in memory only; persistence deferred.

### 3. Four tool stubs
`langchainAgent/tools/` exports `search_products`, `get_product_details`, `add_to_shortlist`, `get_shortlist` as callables with explicit signatures — placeholders for the full behavioral contracts in `specs/catalog-agent/spec.md`.

### 4. State definition
`AgentState` groups `messages` (conversation history), `selected_product` (last chosen product dict), and `shortlist` (list of `{id, quantity}` items) under a TypedDict with `add_shortlist_items` reducer: append new items, sum quantities when an item with the same id is present, and a replace signal that clears and resets the list.

## Risks / Trade-offs

- **[Risk]** The embedding index grows only at startup; new products added to `products.json` require a restart to appear. Mitigation: document restart requirement.
- **[Risk]** Tool stubs exist but implement minimal behavior; callers may assume richer contracts. Mitigation: stubs document their minimal contract; full implementation deferred.
- **[Risk]** Pinning `langchain==1.0.4` / `langgraph==1.0.3` may conflict with other tooling. Mitigation: isolate agent env via dedicated venv under `langchainAgent/`.
- **[Risk]** `sentence-transformers` requires a one-time model download (~90MB) and torch. Mitigation: accepted per the embedding-decision answer.

## Migration Plan

1. Add `langchainAgent/requirements.txt` with `langchain==1.0.4`, `langgraph==1.0.3`, `sentence-transformers`.
2. Add `langchainAgent/state/` module defining `AgentState` and the `add_shortlist_items` reducer.
3. Add `langchainAgent/tools/` module with four named stubs.
4. Add `langchainAgent/services/` module with startup embedding index built from `all_products()`.
5. Add `langchainAgent/agent/` module wireframe referencing `create_agent` from `langchain.agents`.
6. Validate via `pip install -r langchainAgent/requirements.txt` and import checks from `langchainAgent/`.

## Open Questions

None for this base backend setup.
