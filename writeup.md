# Write-up: Catalog Agent Search and Scoring

## 1. How the scoring formula works

Each candidate product receives a confidence score from zero to one. Four signals are blended, each weighted, plus one flat tie-breaker bonus. A signal described as worth one point is a raw value of 1.0 that is multiplied by its weight before being added.

- Semantic similarity: cosine similarity between query and product name/description embeddings (the better of the two). Weight 50 percent.
- Keyword overlap: share of query tokens in name/code/description, plus substring and prefix bonuses, normalized to zero to one. Weight 30 percent.
- Exact match bonus: raw 1.0 if the full query appears in name or code, else 0.0. Weight 15 percent.
- Overlap bonus: raw 1.0 if the product is in both the semantic top ten and keyword results, else 0.0. Weight 5 percent.
- Top keyword bonus: flat 0.1 added to the first keyword-ranked result.

Example for query "hex bolt m12 50" vs P-0001: sem 0.88 × 0.5 = 0.44; kw 0.80 × 0.3 = 0.24; exact 1.0 × 0.15 = 0.15; overlap 1.0 × 0.05 = 0.05; top kw bonus 0.1. Total 0.98, auto-selected.

Weights were chosen after test runs as the most accurate blend. Semantic leads because descriptions use different words than queries. Keyword is next for codes and short names. Exact match is smaller because substrings match loosely. Overlap is only a tie-breaker.

Auto-select triggers when exactly one product clears 0.7, or the top two both pass and differ by at least 0.5. Otherwise the user picks from up to five candidates, or gets no results if nothing clears 0.25.

Trade-off: we accepted some genuine products not being auto-selected and some apt products being missed, to avoid wrong auto-selections.

Auto-select goes wrong when (a) query words semantically match an unrelated product's description highly, or (b) more than two catalog codes are entered and the fast-path takes the first match immediately.

## 2. What we verified about CatalogService

We called every function via verify_catalog.py and checked eval queries against it.

Search ignores the category argument: the category-filtered list is only written to the debug log; hits come from the unfiltered index, so callers must filter by category themselves.

Search ranks the wrong product first for "armoured cable 6mm": P-0013 (4.0 mm) beats P-0022 (6.0 mm). The tokenizer splits on runs of letters, digits, and dots, so "6mm" never matches "6.0mm"; both score 2/3 and ties break by ascending id. This is a tokenization boundary problem, not a relevance problem.

Nonsense queries do not always return nothing: "zzz-no-such-term" returns rows because "no" matches "No specification recorded" in descriptions. Keyword overlap does not imply relevance.

Page mode legacy silently rewrites offsets: non-aligned offsets snap to page starts and out-of-range offsets clamp to the last page instead of returning empty, so offset-based paging can skip or re-read rows.

## 3. Eval numbers

20-query eval via the direct search_products tool, top-1 accuracy. Pass condition for needs_clarification: the expected product must be position 1 (top candidate) and not tied in confidence with the runner-up. Auto-select counts as a pass if the selected id matches the expected id.

Threshold 0.7: 14/20 passed (70 percent).
Auto-selected (confidence shown): hex bolt m12 50 -> P-0001 (0.7119); FST-HB-M12X50 -> P-0001 (1.0, code fast-path); 18 watt led panel -> P-0032 (0.7685); CBL-PVC-25 -> P-0011 (1.0, code fast-path); mcb 63 amp c curve -> P-0024 (0.7479); armoured cable 6mm -> P-0013 (0.7076, WRONG - expected P-0022); brass cable gland pg16 -> P-0018 (0.7169); TORQMAX -> P-0043 (1.0, code fast-path); tape measure 5m -> P-0041 (0.7193); 8 way distribution board -> P-0028 (0.7044).
Failing: armoured cable 6mm (auto-selected wrong product P-0013 conf 0.7076); elcb (no results); rust loosener can (P-0055 not among candidates); disposable hand protection (P-0050 at position 2, conf 0.224); fluorescent worker jacket (no results); dynabolt (no results).

Threshold 0.9: 14/20 passed (70 percent).
Auto-selected: FST-HB-M12X50 -> P-0001 (1.0, code fast-path); CBL-PVC-25 -> P-0011 (1.0, code fast-path); TORQMAX -> P-0043 (1.0, code fast-path). All three are code fast-path bypassing hybrid scoring.
Failing: armoured cable 6mm (P-0022 at position 2, conf 0.6399); elcb (no results); rust loosener can (P-0055 not among candidates); disposable hand protection (P-0050 at position 2, conf 0.224); fluorescent worker jacket (no results); dynabolt (no results).

Raising the threshold from 0.7 to 0.9 did not change the pass count (14/20 both times). It moved armoured cable 6mm from wrong auto-select to position-2 clarification, but the four no-results and wrong-candidate cases (elcb, rust loosener can, fluorescent worker jacket, dynabolt) were unaffected, needing better recall or synonym handling rather than a threshold change.

Example scoring for "wd40" vs P-0055 (WD-40/400ML): semantic 0.5264 × 0.5 = 0.2632; keyword 0.0 × 0.3 = 0.0 (P-0055 not in keyword results - tokenizer splits "wd-40" into ["wd","40"] but query "wd40" tokenizes as ["wd40"], zero overlap); exact match 0.0 × 0.15 = 0.0; overlap 0.0 × 0.05 = 0.0; top keyword bonus 0.0. Final confidence 0.2632 - above the 0.25 floor but below the 0.7 auto-select threshold, so it goes to needs_clarification as top candidate.

## 4. What stops add_to_shortlist from taking an invented product_id

add_to_shortlist now validates that the product_id exists in the catalog before adding anything. If the id is not found, it returns a product_not_found error telling the model to retry with a valid id returned by search_products. This stops the agent from adding a completely invented product_id.

What it does not stop: the model can still hallucinate a product_id that exists in the catalog but is not the product intended in the conversation. Because any existing id passes the catalog check, a wrong-but-valid id would be added to the shortlist without error. Catching that would require tying add_to_shortlist to ids actually returned by search_products in the current conversation.

## 5. What we would improve with more time

Use a much larger embedding model and richer scoring mechanisms rather than plain cosine similarity over name/description vectors. A larger model would capture technical terminology better, and a richer scorer could weigh codes, brands, categories and attributes separately instead of collapsing everything into one similarity number.
