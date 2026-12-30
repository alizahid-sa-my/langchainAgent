from typing import Any, Dict, List

import numpy as np
from sentence_transformers import SentenceTransformer

from catalog import CatalogService  # catalog now vendored under langchainAgent/catalog


_model = None
_name_vecs = None      # shape: (63, 384)
_desc_vecs = None      # shape: (63, 384)
_product_map: Dict[int, Dict[str, Any]] = {}  # idx -> product row

_MODEL_NAME = "all-MiniLM-L6-v2"


def _ensure_model():
    global _model
    if _model is None:
        _model = SentenceTransformer(_MODEL_NAME)
    return _model


def _ensure_index():
    """Build the in-memory embedding index from CatalogService.all_products().
    Idempotent: builds only once; subsequent calls are cheap no-ops.
    Call once at startup so the SentenceTransformer model loads before any
    user interaction."""
    global _name_vecs, _desc_vecs, _product_map

    if _name_vecs is not None and _desc_vecs is not None:
        return {
            "n_products": len(_product_map),
            "name_vecs_shape": _name_vecs.shape,
            "desc_vecs_shape": _desc_vecs.shape,
        }

    rows = CatalogService().all_products()
    _product_map = {i: r for i, r in enumerate(rows)}

    model = _ensure_model()
    names = [r["name"] for r in rows]
    descs = [r["description"] for r in rows]

    _name_vecs = model.encode(names)          # (63, 384)
    _desc_vecs = model.encode(descs)          # (63, 384)

    # Basic consistency check
    assert _name_vecs.shape == (len(rows), 384), f"bad name vec shape: {_name_vecs.shape}"
    assert _desc_vecs.shape == (len(rows), 384), f"bad desc vec shape: {_desc_vecs.shape}"

    return {
        "n_products": len(rows),
        "name_vecs_shape": _name_vecs.shape,
        "desc_vecs_shape": _desc_vecs.shape,
    }


def get_index_state() -> Dict[str, Any]:
    """Return info about the current embedding index state."""
    return {
        "n_products_in_index": len(_product_map) if _product_map else 0,
        "name_vecs_shape": _name_vecs.shape if _name_vecs is not None else None,
        "desc_vecs_shape": _desc_vecs.shape if _desc_vecs is not None else None,
        "initialized": _name_vecs is not None and _desc_vecs is not None,
    }


def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two 1D or 2D arrays (last dim = dim)."""
    a = np.asarray(a, dtype=float).flatten()
    b = np.asarray(b, dtype=float).flatten()
    num = float(np.dot(a, b))
    den = float(np.linalg.norm(a) * np.linalg.norm(b))
    if den == 0:
        return 0.0
    return round(num / den, 6)


def embed_query(query: str) -> np.ndarray:
    """Encode a query string and return a 384-dim vector."""
    model = _ensure_model()
    return model.encode(query)


def embed_product(idx: int) -> Dict[str, np.ndarray]:
    """Return {name: 384-dim, description: 384-dim} for product at given row index."""
    assert 0 <= idx < _name_vecs.shape[0], f"product idx {idx} out of range"
    return {
        "name": _name_vecs[idx],
        "description": _desc_vecs[idx],
    }
