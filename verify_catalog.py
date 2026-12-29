"""Verify CatalogService by calling every function and printing the results.

Run:  python verify_catalog.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "product-catalog-kit"))

from catalog import CatalogService, ProductNotFound


def line(title: str) -> None:
    print()
    print("=" * 60)
    print(title)
    print("=" * 60)


svc = CatalogService()

# -- 1. all_products() -------------------------------------------------
line("all_products()")
rows = svc.all_products()
print(f"count = {len(rows)}")
print(f"first row = {rows[0]}")

# -- 2. list_categories() -----------------------------------------------
line("list_categories()")
cats = svc.list_categories()
print(f"count = {len(cats)}")
print(cats)

# -- 3. search() ---------------------------------------------------------
line("search('hex bolt m12 50')  -- eval query, expect P-0001")
hits = svc.search("hex bolt m12 50")
print(f"returned {len(hits)} rows, top 3:")
for h in hits[:3]:
    print(f"  {h['id']}  {h['name']}  [{h['category']}]")

line("search('cable', category='Cables & Wiring', limit=5)")
hits = svc.search("cable", category="Cables & Wiring", limit=5)
print(f"returned {len(hits)} rows:")
for h in hits:
    print(f"  {h['id']}  {h['name']}")

line("search('mcb 63 amp c curve')  -- eval query, expect P-0024")
hits = svc.search("mcb 63 amp c curve")
print(f"returned {len(hits)} rows, top 3:")
for h in hits[:3]:
    print(f"  {h['id']}  {h['name']}")

line("search('zzz-no-such-term')  -- no matches")
hits = svc.search("zzz-no-such-term")
print(f"returned {len(hits)} rows: {hits}")

line("search('')  -- empty query")
hits = svc.search("")
print(f"returned {len(hits)} rows: {hits}")

# -- 4. search with paging (strict) --------------------------------------
line("search('bolt', limit=5, offset=0) -- strict paging, page 1")
hits = svc.search("bolt", limit=5, offset=0)
print(f"returned {len(hits)} rows: {[h['id'] for h in hits]}")

line("search('bolt', limit=5, offset=5) -- strict paging, page 2")
hits = svc.search("bolt", limit=5, offset=5)
print(f"returned {len(hits)} rows: {[h['id'] for h in hits]}")

# -- 5. page_mode='legacy' comparison -------------------------------------
line("page_mode='legacy' vs 'strict' (limit=5, offset=6)")
strict = CatalogService(page_mode="strict")
legacy = CatalogService(page_mode="legacy")
s_rows = [r["id"] for r in strict.search("bolt", limit=5, offset=6)]
l_rows = [r["id"] for r in legacy.search("bolt", limit=5, offset=6)]
print(f"strict offset=6 -> {s_rows}")
print(f"legacy offset=6 -> {l_rows}")
print("(legacy snaps offset to a page boundary: page = offset // limit)")

# -- 6. search_async() ----------------------------------------------------
line("search_async('armoured cable 6mm')  -- eval query, expect P-0022")


async def run_async():
    return await svc.search_async("armoured cable 6mm")


hits = asyncio.run(run_async())
print(f"returned {len(hits)} rows, top 3:")
for h in hits[:3]:
    print(f"  {h['id']}  {h['name']}")

# -- 7. get_product() ------------------------------------------------------
line("get_product('P-0001')  -- existing")
try:
    p = svc.get_product("P-0001")
    print(p)
except ProductNotFound as e:
    print(f"ProductNotFound: {e}")

line("get_product('P-9999')  -- missing, expect ProductNotFound")
try:
    p = svc.get_product("P-9999")
    print(f"UNEXPECTED: found {p}")
except ProductNotFound as e:
    print(f"caught ProductNotFound, type={type(e).__name__}, args={e.args}")
    print(f"is KeyError subclass: {isinstance(e, KeyError)}")

print()
print("done.")
