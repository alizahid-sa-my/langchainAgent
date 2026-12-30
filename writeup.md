




# Writeup: CatalogService findings

Findings from verification. Calls exercised in `verify_catalog.py`.

## 1. `search()` ignores the `category` argument

`catalog/service.py:120-129` — the category-filtered `rows` is used only in the debug log; `hits = self._index.lookup(query)` is unfiltered, and `_paginate` slices `hits`.

Verified: `svc.search("cable", category="Fasteners")` returns Cable-category products (P-0010–P-0014, P-0017–P-0021), no Fasteners.

Implication: filter by category in the consumer; do not rely on the argument.

## 2. `search()` ranks the wrong product first for `armoured cable 6mm`

Top hit is P-0013 "Armoured Cable 4.0mm"; the expected P-0022 "Armoured Cable 6.0mm" is second.

Cause: the tokenizer `[a-z0-9.]+` keeps dots, so query token `6mm` never matches `6.0mm`; both rows score 2/3 (`armoured`, `cable`), and ties break by ascending id.

## 3. Nonsense queries are not guaranteed to return nothing

`search("zzz-no-such-term")` returns 2 rows: the query token `no` matches description text ("No specification recorded"). Keyword overlap does not imply relevance.

## 4. `page_mode="legacy"` silently rewrites offsets

`_paginate` derives a page index from offset: `page = min(offset // limit, pages - 1)`, `start = page * limit`.

- Non-aligned offsets snap to the page start: with limit=5, offset=6 returns rows 5–9 (strict returns rows 6–10).
- Out-of-range offsets clamp to the last page instead of returning `[]`: with 5 total matches, limit=5, offset=6, legacy returned rows 0–4 again while strict returned `[]`.

Documented as intentional (older catalog host behavior), but a consumer paging by offset can silently skip or re-read rows.
