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
search_products SHALL combine semantic ranking (embeddings) with keyword matching on product names and codes into a single ranked result, including a bonus for an exact match and a bonus when both strategies return the same product.

#### Scenario: Hybrid ranking returns a single ranked list
- **WHEN** search_products is called with a query
- **THEN** the tool returns one merged ranking of candidate products

### Requirement: search_products selects automatically on high confidence
When search_products returns exactly one high-confidence result, the tool SHALL auto-select that product and update the agent state.

#### Scenario: Single high-confidence result
- **WHEN** search_products finds exactly one result above the confidence threshold
- **THEN** that product is selected and the tool result confirms the selection

### Requirement: search_products requests clarification for multiple low-confidence results
When search_products finds several results below the confidence threshold, the tool SHALL return the top results with status needs_clarification and SHALL NOT auto-select any product.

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
