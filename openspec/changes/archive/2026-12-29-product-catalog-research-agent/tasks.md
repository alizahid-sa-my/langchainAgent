# Tasks

## 1. Dependency baseline

- [x] 1.1 Create langchainAgent/requirements.txt pinning langchain==1.0.4, langgraph==1.0.3, and sentence-transformers; verify pip install -r langchainAgent/requirements.txt succeeds

## 2. Agent state

- [x] 2.1 Create langchainAgent/state/ defining AgentState with messages (Annotated[list, add_messages]), selected_product (Optional[Dict[str, Any]]), and shortlist (Annotated[Optional[List[Dict]], add_shortlist_items]), plus the custom add_shortlist_items reducer that appends new items, sums quantities when an item with the same id is already present, and supports a replace signal that clears and resets the list; verify reducer behavior with a small state test

## 3. Tool stubs

- [x] 3.1 Create langchainAgent/tools/ exposing four function stubs: search_products, get_product_details, add_to_shortlist, and get_shortlist; verify all four are importable callables

## 4. Embedding service

- [x] 4.1 Create langchainAgent/services/ with a startup function that uses CatalogService.all_products(), embeds each product's name and description separately with sentence-transformers all-MiniLM-L6-v2 (384-dim), and stores both embedding sets in memory; verify the index has one name embedding and one description embedding per product

## Workflow follow-up

- Archive the change once all tasks are complete and verified.
- Verify the archived result with openspec validate.
