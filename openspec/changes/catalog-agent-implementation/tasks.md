# Tasks

## 1. Hybrid search tool

- [x] 1.1 Implement `search_products` in `langchainAgent/tools/` as hybrid search: semantic scores from the in-memory embedding index (name + description vectors via `services/`) merged with the keyword ranking from `CatalogService.search()`, with an exact-match bonus, an overlap bonus for products both strategies return, and a default confidence threshold of 0.7; verify a direct query (e.g. "hex bolt m12 50") returns the expected product auto-selected
- [x] 1.2 Implement the three return behaviours in `search_products`: single high-confidence result → auto-select with `get_product_details` info; several below threshold → top 5 with status "needs_clarification" (tool owns the question, no model-invented follow-ups); no results → friendly message suggesting alternatives; verify each behaviour with a test query per case

## 2. Remaining tools

- [x] 2.1 Implement `get_product_details` (async) returning product data for a known id and a graceful error for an unknown id; verify both cases
- [x] 2.2 Implement `add_to_shortlist` (validates the product id against the catalog, validates quantity > 0, checks quantity against available stock — `stock - current shortlisted qty` — returning `error: "not_enough_stock"` without changing the shortlist when exceeded, reads state via `InjectedState`, and returns a `Command(update={"shortlist": new_items})` so the reducer merges quantities; supports `clear=True` to reset the shortlist via `Command(update={"shortlist": {"__replace__": True}})` which the reducer processes through `add_shortlist_items`) and `get_shortlist` (reads `shortlist` via `InjectedState` and returns its current merged items); verify duplicate-id quantity merge, the invalid-quantity error case, the not_enough_stock case (requested qty above available stock leaves shortlist unchanged), and the clear case (`clear=True` empties the shortlist)

## 3. Agent wiring

- [x] 3.1 Create `langchainAgent/agent/` with one agent built via `create_agent` from `langchain.agents` (not `create_react_agent`), a system prompt governing tool selection and response behaviour (including: never invent product ids, only use ids tools returned; present the tool's direct output for clarifications), the four tools, state wiring with tools reading state via `InjectedState`; verify the agent object builds and registers all four tools
- [x] 3.2 Add a logging/trace middleware wrapping the model call and a validation middleware on tool inputs (product id exists in catalog, quantity is a positive integer); verify the logging middleware executes around the model call and the validation middleware rejects an invalid quantity gracefully

## 4. Model config and terminal chat

- [x] 4.1 Add OpenRouter model configuration with a placeholder (base URL + model name + key read from environment/config, unset until provided); verify the agent loads with the placeholder and fails gracefully when no key is set
- [x] 4.2 Add a terminal chat entry point (`langchainAgent/chat.py` or equivalent): plain input()/print() loop, prints agent responses, presents clarification choices as a numbered list (user selects by typing the number), exit command; verify a chat session can send a message and receive a response end-to-end once a key is provided
- [ ] 4.3 Verify the clarification flow end-to-end: ambiguous query → choices printed as a numbered list → user types a number → chosen product's details returned directly from `get_product_details` (not a model summary)

## Workflow follow-up

- Archive the change once all tasks are complete and verified.
- Verify the archived result with `openspec validate`.
