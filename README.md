# Sudu AI Product Catalog Research Agent

LangChain agent that researches the product catalog from a terminal, built with `create_agent` (not `create_react_agent`), LangGraph state, hybrid search (semantic + keyword), four tools, middleware, and code fast-path lookup.

## Project structure

```
langchainAgent/
├── .env                      # OpenRouter API key + model config
├── chat.py                   # Terminal chat entry point
├── model_config.py           # OpenRouter config + real vs placeholder model
├── requirements.txt          # Python dependencies
├── verify_catalog.py         # CatalogService verification script
├── writeup.md                # CatalogService findings
├── eval/
│   ├── queries.json          # 20 eval queries with expected product IDs
│   └── run_eval.py           # Eval runner (direct tool mode + full agent mode)
├── agent/                    # Agent builder (create_agent, middleware, system prompt)
├── tools/                    # Four catalog tools (search_products, get_product_details, add_to_shortlist, get_shortlist)
├── catalog/                  # CatalogService (read-only wrapper around product-catalog-kit)
├── data/                     # products.json (63 products, 10 categories)
├── services/                 # Embedding index + similarity helpers
├── state/                    # AgentState + add_shortlist_items reducer
└── openspec/                 # OpenSpec specs & changes
```

## Setup

### 1. Install dependencies

```bash
cd langchainAgent
pip install -r requirements.txt
```

### 2. Configure OpenRouter

Edit `langchainAgent/.env` and add your OpenRouter API key:

```
OPENROUTER_API_KEY=sk-or-your-real-key
OPENROUTER_MODEL=openrouter/free
```

The key is already present in `.env` (a placeholder from setup). Replace it with your real key to use the actual LLM; without it, the `PlaceholderChatModel` runs (suitable for tool flow testing only).

## Run the agent (terminal chat)

```bash
cd langchainAgent
python chat.py
```

Type messages at the `>` prompt:
- `"hex bolt m12 50"` → auto-selects P-0001 (high-confidence match)
- `"FST-HB-M12X50"` → code fast-path → auto-selects P-0001 (bypasses scoring)
- `"do you have CBL-PVC-25 in stock"` → code fast-path
- `"stainless"` → needs_clarification (5 candidates, pick by number)
- `"xylophone quantum frobnicator"` → no_results
- `"exit"` → quit

When `needs_clarification` appears, type a number to select; the agent calls `get_product_details` directly (not a model summary).

## Run eval

The eval suite tests `search_products` against `eval/queries.json` (20 queries with `expected_id`).

### Direct tool mode (default — deterministic, no API key needed)

```bash
cd langchainAgent
python -m eval.run_eval
```

Sample output:

```
Running 20 eval queries …
Tuning: threshold=0.7, top_k=5
Mode: direct search_products tool call
======================================================================
[PASS] 'hex bolt m12 50'
[PASS] 'FST-HB-M12X50'
...
Summary: 15/20 passed, 5 failed
```

Exit code is 0 when all pass, 1 otherwise (useful for CI).

### Full agent mode (LLM routing — needs real OpenRouter key)

```bash
cd langchainAgent
python -m eval.run_eval --use-agent
```

### Tuning options

| Option | Default | Description |
|--------|---------|-------------|
| `--threshold` | `0.7` | Confidence threshold for `auto_select` |
| `--top-k` | `5` | Top candidates shown for `needs_clarification` |
| `--verbose` | | Show expected/got/reason on failures |
| `--out <path>` | | Write JSON results to file (e.g., `--out results.json`) |
| `--queries <path>` | `eval/queries.json` | Alternative query file |

Example:

```bash
python -m eval.run_eval --threshold 0.6 --top-k 10 --verbose --out results.json
```

### Eval queries

`eval/queries.json` contains 20 queries:

| Query | Expected ID |
|-------|-------------|
| hex bolt m12 50 | P-0001 |
| FST-HB-M12X50 | P-0001 |
| 18 watt led panel | P-0032 |
| heavy duty galvanised hex bolt m12 | P-0002 |
| CBL-PVC-25 | P-0011 |
| mcb 63 amp c curve | P-0024 |
| armoured cable 6mm | P-0022 |
| brass cable gland pg16 | P-0018 |
| TORQMAX | P-0043 |
| wd40 | P-0055 |
| elcb | P-0026 |
| hard hat with vents | P-0049 |
| rust loosener can | P-0055 |
| disposable hand protection | P-0050 |
| fluorescent worker jacket | P-0052 |
| spike arrestor for switchboard | P-0029 |
| dynabolt | P-0007 |
| tape measure 5m | P-0041 |
| 8 way distribution board | P-0028 |
| steel toe boots size 7 | P-0053 |

## Features implemented

- **Hybrid search**: semantic (embeddings) + keyword (`CatalogService._KeywordIndex`) merged with bonuses (exact match +1.0, overlap +0.05, top keyword +0.1)
- **Code fast-path**: whole-token catalog code match (`FST-HB-M12X50`, `CBL-PVC-25`, `TORQMAX`) bypasses scoring entirely → `auto_select`; ambiguous codes fall through to scoring
- **Description truncation**: 200 chars in search results and `get_product_details`; price/stock omitted from search results
- **Shortlist**: `add_to_shortlist(product_id, quantity, clear=False)` with stock validation; `clear=True` resets via `__replace__` signal
- **Middleware**: LoggingMiddleware + ValidationMiddleware
- **Async tool**: `get_product_details` is `async`
- **State**: `AgentState` with `messages`, `selected_product`, `shortlist` via `InjectedState`
- **Terminal chat**: numbered clarification choices, user selects by number

## Validation

```bash
cd langchainAgent
openspec validate --specs --json
```

## Key files

- `tools/__init__.py` — four tools, code fast-path, hybrid scoring
- `agent/__init__.py` — `make_agent()`, system prompt, LoggingMiddleware, ValidationMiddleware
- `chat.py` — terminal chat entry point
- `model_config.py` — OpenRouter config, real vs placeholder model
- `services/__init__.py` — embedding index, cosine similarity
- `state/__init__.py` — `AgentState`, `add_shortlist_items` reducer

## Off-limits

- `product-catalog-kit/**` — never modified (used read-only via `CatalogService`)
- `langchainAgent/catalog/service.py` — restored to kit copy, never modified
