# catalog-agent Specification

## Purpose
Defines the observable behavior of the product catalog research agent: the pinned runtime, the startup embedding index, the four agent tools, and the state-shortlist contract.

## Requirements

### Requirement: Agent runtime dependencies are pinned
The agent runtime SHALL pin the exact versions of langchain and langgraph in its requirements file: langchain 1.0.4 and langgraph 1.0.3.

#### Scenario: Dependencies resolve to pinned versions
- **WHEN** the requirements file is installed with pip
- **THEN** the installed langchain version is 1.0.4 and the installed langgraph version is 1.0.3

### Requirement: Startup embedding index embeds name and description separately
On startup the embedding index SHALL be built from the products returned by CatalogService.all_products(), with one embedding per product for its name and one embedding per product for its description, both held in memory.

#### Scenario: Startup builds the index
- **WHEN** the agent service starts
- **THEN** for every product there are two embedding entries: one for the product name and one for the product description

### Requirement: The four catalog tools exist
The agent tool layer SHALL expose exactly four tool functions: search_products, get_product_details, add_to_shortlist, and get_shortlist.

#### Scenario: Tools are callable
- **WHEN** the tool layer module is imported
- **THEN** search_products, get_product_details, add_to_shortlist, and get_shortlist are all available as callables

### Requirement: search_products combines semantic and keyword strategies
search_products SHALL combine semantic ranking from the in-memory embedding index with the keyword ranking from `CatalogService.search()` into a single ranked result, including a bonus for an exact match and a bonus when both strategies return the same product.

#### Scenario: Hybrid ranking returns a single ranked list
- **WHEN** search_products is called with a query
- **THEN** the tool returns one merged ranking of candidate products

### Requirement: search_products selects automatically on high confidence
When search_products returns exactly one high-confidence result (score at or above the default confidence threshold of 0.7), the tool SHALL auto-select that product, update the agent state, and make the product's details (from `get_product_details`) available to the user.

#### Scenario: Single high-confidence result
- **WHEN** search_products finds exactly one result at or above the confidence threshold
- **THEN** that product is selected and the user receives its product details

### Requirement: search_products requests clarification for multiple low-confidence results
When search_products finds several candidates below the confidence threshold (default 0.7), the tool SHALL return the top results with status needs_clarification and SHALL NOT auto-select any product. The tool owns the clarifying question.

#### Scenario: Multiple low-confidence results
- **WHEN** search_products finds several candidates below the confidence threshold
- **THEN** the tool returns the top results with status "needs_clarification"

### Requirement: search_products reports no results
When search_products finds no results, the tool SHALL return a friendly message suggesting alternatives.

#### Scenario: No matching products
- **WHEN** search_products finds no matching products
- **THEN** the tool returns a friendly message suggesting alternative queries

### Requirement: get_product_details returns a product by id
When get_product_details is called with a known product id, the tool SHALL return that product's data.

#### Scenario: Known product id
- **WHEN** get_product_details is called with an existing product id
- **THEN** the tool returns the matching product data

### Requirement: get_product_details handles unknown ids gracefully
When get_product_details is called with an id that is not in the catalog, the tool SHALL handle the error gracefully instead of raising.

#### Scenario: Unknown product id
- **WHEN** get_product_details is called with a nonexistent product id
- **THEN** the tool returns a graceful error message for the unknown id

### Requirement: add_to_shortlist merges quantities for the same product
When add_to_shortlist is called for a product id already present in the shortlist, the stored quantity of that item SHALL be increased by the new quantity.

#### Scenario: Duplicate product id
- **WHEN** add_to_shortlist adds quantity 5 for a product id already in the shortlist with quantity 2
- **THEN** the shortlist item for that id has quantity 7

### Requirement: get_shortlist returns the current shortlist
When get_shortlist is called, the tool SHALL return the current shortlist state.

#### Scenario: Shortlist retrieval
- **WHEN** get_shortlist is called
- **THEN** the tool returns the current shortlist items with merged quantities

### Requirement: The shortlist reducer supports replacement
The shortlist reducer SHALL support a replace signal that clears the shortlist and resets it to an empty state.

#### Scenario: Replace signal
- **WHEN** the replace signal is received
- **THEN** the shortlist is cleared and reset

### Requirement: Tool results are bounded to 2000 characters
Every tool result SHALL fit within 2000 characters, truncating or dropping content that would exceed the limit.

#### Scenario: Long tool result
- **WHEN** a tool result would exceed 2000 characters
- **THEN** the tool returns a truncated version that fits within the limit

### Requirement: Agent is constructed with create_agent
The agent SHALL be built as one agent using `create_agent` from `langchain.agents`, configured with a system prompt, the four catalog tools, and state.

#### Scenario: Agent exists with registered tools
- **WHEN** the agent module is loaded
- **THEN** a single agent built with `create_agent` is available with `search_products`, `get_product_details`, `add_to_shortlist`, and `get_shortlist`

### Requirement: System prompt governs tool selection and response behaviour
The agent SHALL have a system prompt that directs when to call each tool and how to respond to the user.

#### Scenario: Prompt defines tool selection
- **WHEN** the agent receives a user message
- **THEN** its system prompt instructs it to choose the appropriate catalog tool before responding

### Requirement: Model call is wrapped by middleware
The agent SHALL have at least one middleware wrapping the model call.

#### Scenario: Middleware executes around the model call
- **WHEN** the agent calls the model
- **THEN** the configured middleware runs around that model call

### Requirement: At least one tool is genuinely async
At least one of the four catalog tools SHALL be genuinely asynchronous.

#### Scenario: Async tool is awaited
- **WHEN** the agent invokes the asynchronous tool
- **THEN** the tool runs asynchronously and its result is awaited

### Requirement: Agent is chat-driven from the terminal
The agent SHALL be usable through a terminal chat interface with no frontend.

#### Scenario: Terminal chat session
- **WHEN** the user runs the terminal entry point
- **THEN** the user can send messages and receive agent responses in the terminal

#### Scenario: Clarification choices presented as a numbered list
- **WHEN** search_products returns needs_clarification during a terminal chat
- **THEN** the choices are presented as a numbered list and the user selects by typing a number

### Requirement: Model is configured for OpenRouter
The agent SHALL configure its model through OpenRouter, with a placeholder configuration until a key is provided.

#### Scenario: OpenRouter placeholder config
- **WHEN** the agent is started without a provided OpenRouter key
- **THEN** the placeholder configuration is used and the model is configured for OpenRouter

### Requirement: Clarification selection returns the chosen product's details directly
When search_products returns needs_clarification and the user selects one of the presented choices, the agent SHALL call get_product_details for the chosen product and return the tool's direct result rather than a model-generated summary.

#### Scenario: User selects from clarification choices
- **WHEN** the user selects a product from the clarification choices
- **THEN** get_product_details is called for the chosen product and its direct result is returned to the user

### Requirement: Agent state is stored in memory
The agent SHALL keep its state in memory only, with no database or external persistence.

#### Scenario: No database is used
- **WHEN** the agent stores shortlist or selected-product state
- **THEN** the state is held in memory only

### Requirement: Tools read state via InjectedState
Tools SHALL declare state parameters annotated with `InjectedState`, and LangGraph SHALL inject the current `AgentState` into those parameters at tool-call time. Each tool returns either a `Dict[str, Any]` or a LangGraph `Command` to update state; the reducer handles quantity merging and replace signals.

#### Scenario: Tool reads shortlist via InjectedState
- **WHEN** `add_to_shortlist` is invoked with a product id and quantity
- **THEN** the tool reads the current `shortlist` from the injected `AgentState`, validates the id and quantity, and returns a `Command(update={"shortlist": new_items})` that the reducer processes through `add_shortlist_items`

#### Scenario: Tool clears the shortlist via replace signal
- **WHEN** `add_to_shortlist` is invoked with `clear=True`
- **THEN** the tool returns a `Command(update={"shortlist": {"__replace__": True}})` and the shortlist is reset to an empty state via the reducer

#### Scenario: Tool returns Dict without state change
- **WHEN** `get_product_details` or `get_shortlist` is invoked
- **THEN** the tool returns a `Dict[str, Any]` with the requested data; LangGraph does not modify state

### Requirement: add_to_shortlist validates stock
`add_to_shortlist` SHALL validate the requested quantity against available catalog stock (stock minus quantity already shortlisted for that product). If the requested quantity exceeds available stock, it SHALL return a ``Dict`` with ``error: "not_enough_stock"`` and leave the shortlist unchanged.

#### Scenario: Request exceeds available stock
- **WHEN** `add_to_shortlist` is invoked with a quantity above available stock
- **THEN** it returns ``{"error": "not_enough_stock", ...}`` and does not modify the shortlist

#### Scenario: Stock check accounts for existing shortlist quantity
- **WHEN** quantity already shortlisted + requested quantity <= product stock
- **THEN** the addition is accepted and quantities merge via the reducer
