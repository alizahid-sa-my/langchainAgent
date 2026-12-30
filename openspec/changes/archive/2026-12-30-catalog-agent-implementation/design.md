# Design

## Context

The base backend (requirements pins, `AgentState` with `add_shortlist_items` reducer, four tool stubs, in-memory embedding index from `CatalogService.all_products()`) is already in place under `langchainAgent/`. This change wires the tools into a working agent. See proposal.md for motivation and specs/catalog-agent/spec.md for the requirement contract.

## Goals / Non-Goals

**Goals:**
- One agent built via `create_agent` from `langchain.agents` with a system prompt, the four tools, state, a model-call middleware, and at least one genuinely async tool (`get_product_details`).
- `search_products` = hybrid ranking: semantic scores from the in-memory embedding index (name + description vectors) merged with the keyword ranking from `CatalogService.search()`; default confidence threshold 0.7.
- General user statements are passed directly to `search_products`; a dedicated product-extraction step is deferred (hybrid scoring already filters noise against the 63-product catalog).
- Clarification flow: high-confidence → return `get_product_details` info; multiple ambiguous below threshold → return choices and let the user select (the tool's direct return, not model output); none → friendly message with alternatives.
- Terminal chat entry point (no frontend). Model via OpenRouter with a placeholder config (key supplied later).

**Non-Goals:**
- No database; state stays in memory (shortlist reducer, selected_product).
- Full tuning of the scoring formula (weights, exact-match bonuses) is deferred; this phase uses the merge/scoring already specified.
- Any changes to `product-catalog-kit` or `data/products.json`.

## Decisions

### 1. `create_agent` (not `create_react_agent`)
`create_agent` from `langchain.agents` is used because it exposes a `middleware` parameter; `create_react_agent` does not. The agent gets the system prompt, the four tools, and state wiring.

### 2. Keyword half from CatalogService
The keyword half of the hybrid is `CatalogService.search()` (its existing `_KeywordIndex` ranking on name/code/description). We consume it as a read-only input; we do not patch it. The semantic half uses the in-memory name/description vectors already built in `services/`.

### 3. Scoring merge
Each candidate product gets a combined score:
- semantic score (best cosine similarity over name and description vectors)
- keyword score from CatalogService ranking
- bonus +1.0 for an exact substring match in name or code
- bonus +1.0 when both strategies return the same product (overlap bonus)
The confidence threshold is 0.7; one high-confidence result → auto-select and return its details via get_product_details; several below → top results with status "needs_clarification"; none → friendly message with alternatives.

### 3b. Search result shape and description truncation
Search results (`auto_select` product and `needs_clarification` candidates) are compact summaries:
- `price` and `stock` are omitted (they can be looked up via `get_product_details` when needed for shortlisting).
- `description` is truncated to 200 chars (with a trailing "..." if cut).
`get_product_details` returns the full product record with the description truncated to the same 200-char bound.

### 4. Product-extraction step — deferred
The product-extraction step for handling general user statements is deferred. Raw statements are passed directly to `search_products`; the hybrid scoring (semantic + keyword) filters signal from noise against the 63-product catalog. An extraction node can be added later if noise proves to be a real problem.

### 5. State reading via InjectedState
Four tools read the live `AgentState` through `Annotated[..., InjectedState]` so each tool receives the current conversation history, `selected_product`, and `shortlist` at call time. The pattern and per-tool reads are:

- **`search_products(query)`** — query comes from the user; reads no state fields; returns a `Dict` with the ranking + status (`auto_select` / `needs_clarification` / `no_results`). The result does not modify state.

- **`get_product_details(product_id)`** — async tool; reads no state fields; fetches from `CatalogService` by id; returns a `Dict` with product data or an error message; result does not modify state.

- **`add_to_shortlist(product_id, quantity, clear=False)`** — reads `shortlist` from state via `InjectedState`. It validates that the `product_id` exists in the catalog, that `quantity > 0`, and that the requested quantity does not exceed available stock (`stock - current shortlisted qty`). If over stock, returns a `Command(update={"shortlist": new_items})` where LangGraph runs the update through the field's reducer (`add_shortlist_items`); otherwise appends/merges the item. The reducer merges quantities by id. When `clear=True`, the tool returns `Command(update={"shortlist": {"__replace__": True}})`, which clears the shortlist and optionally applies replacement `items`.

- **`get_shortlist()`** — reads `shortlist` from state via `InjectedState` and returns a `Dict` with the current items. Since the reducer already merged quantities on previous `add_to_shortlist` calls, the returned list reflects the merged state without the tool needing to re-merge.

The reducer (`add_shortlist_items`) is the **single source of truth for quantity merging** — tools never mutate state directly; they propose updates via `Command`, and the reducer decides how to combine them. The reducer also understands a `__replace__: True` signal that clears the shortlist (optionally then applying replacement `items`).

### 6. Clarification flow returns tool output
When `search_products` returns `needs_clarification`, the choices are presented in the terminal as a **numbered list**; the user types a number to select, and the agent calls `get_product_details` on the chosen id; the result returned is the tool's direct output (the product details dict), not a model summary.

### 7. Middleware: logging/trace + validation
Two middlewares are added: a **logging/trace middleware wrapping the model call** (satisfies the middleware requirement; observability of model invocations) and a **validation middleware on tool inputs** (product id exists in the catalog, quantity is a positive integer) that reports graceful errors instead of raising.

### 8. Model via OpenRouter, placeholder config
The model config is a placeholder (endpoint/model name left unset) until an OpenRouter key is supplied. The chat entry point reads config from env/placeholder file.

## Risks / Trade-offs

- **[Risk] The agent may call tools with invented product ids** → Accepted for now; mitigate later (e.g., tools validate ids against the catalog, and the model is instructed via the system prompt to only use ids the tools returned).
- **[Risk] No extraction step means raw statement noise reaches ranking** → Accepted for now; the 63-product catalog is small enough that hybrid scoring tolerates it. Revisit if eval shows degradation.
- **[Risk] Threshold default 0.7 is a guess** → Document as provisional; will be tuned via eval (20 fixed queries) per the pre-task.
- **[Risk] Terminal chat without frontend** → Keep it a plain `input()`/`print()` loop; no UI dependencies.

## Migration Plan

1. Implement hybrid `search_products` (semantic + CatalogService keyword, merged scoring, threshold 0.7) in the tools.
2. Wire `create_agent` with system prompt, four tools, middleware, state.
3. Add terminal chat entry point reading from stdin.
4. Add OpenRouter model config (placeholder; activate when key is provided).

## Open Questions

None for this phase; the scoring formula and threshold tuning are explicitly deferred per the plan.
