"""Loads the trained models from AI_MODELS_DIR and runs predictions.

Each model is a scikit-learn Pipeline (preprocessing + Random Forest) saved with
scikit-learn 1.6.1, so the backend must use that version (see requirements.txt).
The pipelines encode categories themselves, so callers pass raw feature values.
"""
import hashlib
import json
import threading
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from django.conf import settings

from .models import ModelVersion

Kind = ModelVersion.Kind


@dataclass(frozen=True)
class ModelSpec:
    kind: str
    folder: str
    model_file: str
    metadata_file: str


SPECS = {
    Kind.DEMAND: ModelSpec(Kind.DEMAND, "demand_forecasting_model",
                           "demand_forecasting_model.pkl", "demand_model_metadata.json"),
    Kind.LEAD_TIME: ModelSpec(Kind.LEAD_TIME, "lead_time_model",
                              "supplier_lead_time_model.joblib", "model_metadata.json"),
    Kind.RISK: ModelSpec(Kind.RISK, "inventory_risk_model",
                         "inventory_risk_classifier.joblib", "model_metadata.json"),
}


class ModelNotAvailable(Exception):
    pass


class FeatureError(ValueError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def register_models():
    """Create a ModelVersion for each model file found (skipped if the file is unchanged).

    Returns a list of (kind, ModelVersion, created).
    """
    results = []
    base = Path(settings.AI_MODELS_DIR)
    for spec in SPECS.values():
        model_path = base / spec.folder / spec.model_file
        meta_path = base / spec.folder / spec.metadata_file
        if not model_path.exists():
            results.append((spec.kind, None, False))
            continue
        metadata = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        digest = _sha256(model_path)
        current = ModelVersion.objects.filter(kind=spec.kind, is_active=True).first()
        if current and current.file_sha256 == digest:
            results.append((spec.kind, current, False))
            continue
        ModelVersion.objects.filter(kind=spec.kind, is_active=True).update(is_active=False)
        mv = ModelVersion.objects.create(
            kind=spec.kind,
            name=metadata.get("model_name", spec.folder),
            algorithm=metadata.get("algorithm", metadata.get("model_name", "")),
            file_path=f"{spec.folder}/{spec.model_file}",
            file_sha256=digest,
            target=metadata.get("target", ""),
            features=metadata.get("features", []),
            metadata=metadata,
        )
        _cache.pop(spec.kind, None)
        results.append((spec.kind, mv, True))
    return results


_cache: dict = {}
_lock = threading.Lock()


def get_model(kind):
    """Return (pipeline, ModelVersion) for the active version of `kind`, loading it once."""
    mv = ModelVersion.objects.filter(kind=kind, is_active=True).first()
    if mv is None:
        raise ModelNotAvailable(f"No active {kind} model. Run: python manage.py register_models")
    cached = _cache.get(kind)
    if cached and cached[1].pk == mv.pk:
        return cached
    with _lock:
        cached = _cache.get(kind)
        if cached and cached[1].pk == mv.pk:
            return cached
        path = Path(settings.AI_MODELS_DIR) / mv.file_path
        if not path.exists():
            raise ModelNotAvailable(f"Model file not found: {path}")
        pipeline = joblib.load(path)
        _cache[kind] = (pipeline, mv)
        return _cache[kind]


def _frame(pipeline, rows):
    """Build the input DataFrame in the column order the pipeline was trained with."""
    columns = list(pipeline.feature_names_in_)
    missing = sorted({c for row in rows for c in columns if c not in row})
    if missing:
        raise FeatureError(f"Missing features: {', '.join(missing)}. Required: {', '.join(columns)}")
    return pd.DataFrame([{c: row[c] for c in columns} for row in rows], columns=columns)


def _tree_quantiles(pipeline, X, quantiles):
    """Spread of the individual trees' predictions: a simple uncertainty range for a Random Forest."""
    preprocess, forest = pipeline[:-1], pipeline[-1]
    Xt = preprocess.transform(X)
    per_tree = np.stack([tree.predict(Xt) for tree in forest.estimators_])  # (n_trees, n_rows)
    return {q: np.percentile(per_tree, q * 100, axis=0) for q in quantiles}


def known_categories(kind=Kind.DEMAND):
    """Values each categorical feature was trained on, e.g. {"product_id": [...], "product_category": [...]}."""
    pipeline, _ = get_model(kind)
    out = {}
    for _, transformer, columns in pipeline[0].transformers_:
        steps = getattr(transformer, "steps", [(None, transformer)])
        encoder = next((s for _, s in steps if hasattr(s, "categories_")), None)
        if encoder is not None:
            out.update({col: [str(c) for c in cats] for col, cats in zip(columns, encoder.categories_)})
    return out


def predict_demand(rows):
    """Model 1. Returns [{predicted_demand, p10, p90}] (units over the next 7 days)."""
    pipeline, mv = get_model(Kind.DEMAND)
    X = _frame(pipeline, rows)
    point = pipeline.predict(X)
    q = _tree_quantiles(pipeline, X, [0.1, 0.9])
    return mv, [
        {"predicted_demand": max(0.0, float(p)), "p10": max(0.0, float(lo)), "p90": max(0.0, float(hi))}
        for p, lo, hi in zip(point, q[0.1], q[0.9])
    ]


def predict_lead_time(rows):
    """Model 2. Returns [{predicted_lead_time_days, p90_lead_time_days}].

    The P90 here is the spread of the forest's trees; it is replaced by a quantile
    model once Model 2 is improved (plan Section 5.2).
    """
    pipeline, mv = get_model(Kind.LEAD_TIME)
    X = _frame(pipeline, rows)
    point = pipeline.predict(X)
    q = _tree_quantiles(pipeline, X, [0.9])
    return mv, [
        {"predicted_lead_time_days": max(0.0, float(p)),
         "p90_lead_time_days": max(float(p), float(hi))}
        for p, hi in zip(point, q[0.9])
    ]


def predict_risk(rows):
    """Model 3. Returns [{risk_class, probabilities}]."""
    pipeline, mv = get_model(Kind.RISK)
    X = _frame(pipeline, rows)
    labels = pipeline.predict(X)
    probs = pipeline.predict_proba(X)
    classes = [str(c) for c in pipeline.classes_]
    return mv, [
        {"risk_class": str(label), "probabilities": {c: round(float(p), 4) for c, p in zip(classes, row)}}
        for label, row in zip(labels, probs)
    ]
