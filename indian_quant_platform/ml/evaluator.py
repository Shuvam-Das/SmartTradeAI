"""Machine Learning Model Evaluation and Out-of-Sample Validation.

Enforces strict time-series splits, calculates Brier scores, ROC-AUC, Precision,
compares against naive prior baselines, and rejects models that fail out-of-sample testing.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

from indian_quant_platform.data.database import DatabaseManager, get_db
from indian_quant_platform.ml.feature_pipeline import FeaturePipeline
from indian_quant_platform.ml.models import QuantMLClassifier

logger = logging.getLogger(__name__)


def compute_roc_auc(y_true: np.ndarray, y_scores: np.ndarray) -> float:
    """Computes Area Under ROC Curve via Mann-Whitney U statistic (pure NumPy)."""
    pos = y_scores[y_true == 1]
    neg = y_scores[y_true == 0]
    n_pos = len(pos)
    n_neg = len(neg)
    if n_pos == 0 or n_neg == 0:
        return 0.5
    # Count pairs where pos > neg
    u = 0.0
    for p in pos:
        u += np.sum(p > neg) + 0.5 * np.sum(p == neg)
    return float(u / (n_pos * n_neg))


@dataclass
class ModelEvaluationReport:
    """Institutional evaluation report for ML model."""
    model_name: str
    version: str
    symbol: str
    train_samples: int
    test_samples: int
    test_accuracy_pct: float
    test_precision_pct: float
    test_recall_pct: float
    test_roc_auc: float
    test_brier_score: float
    baseline_brier_score: float
    high_confidence_win_rate_pct: float  # Win rate when P(Y=1) > 0.60
    feature_importances: Dict[str, float]
    is_approved: bool
    verdict: str


class MLEvaluator:
    """Manages time-series training, evaluation, and registry persistence."""

    def __init__(self, db: Optional[DatabaseManager] = None) -> None:
        self.db = db or get_db()
        self.pipeline = FeaturePipeline()

    def train_and_evaluate(
        self,
        df_ohlcv: pd.DataFrame,
        symbol: str,
        train_ratio: float = 0.70,
    ) -> Optional[ModelEvaluationReport]:
        """Trains model on chronological split and verifies out-of-sample predictive edge."""
        X, y = self.pipeline.create_dataset(df_ohlcv)
        if len(X) < 60:
            logger.warning(f"Insufficient samples for ML research on {symbol} ({len(X)} rows)")
            return None

        split_idx = int(len(X) * train_ratio)
        X_train, y_train = X.iloc[:split_idx], y.iloc[:split_idx]
        X_test, y_test = X.iloc[split_idx:], y.iloc[split_idx:]

        # Train model
        model = QuantMLClassifier()
        model.fit(X_train, y_train)

        # Predict probabilities on out-of-sample test set
        test_probs = model.predict_proba(X_test)
        test_preds = (test_probs >= 0.50).astype(int)
        y_test_arr = y_test.values

        # Evaluation metrics
        n_test = len(y_test_arr)
        acc = (np.sum(test_preds == y_test_arr) / n_test) * 100.0

        tp = np.sum((test_preds == 1) & (y_test_arr == 1))
        fp = np.sum((test_preds == 1) & (y_test_arr == 0))
        fn = np.sum((test_preds == 0) & (y_test_arr == 1))

        precision = (tp / (tp + fp) * 100.0) if (tp + fp) > 0 else 0.0
        recall = (tp / (tp + fn) * 100.0) if (tp + fn) > 0 else 0.0

        roc_auc = compute_roc_auc(y_test_arr, test_probs)

        # Brier Score (lower is better)
        brier = float(np.mean((test_probs - y_test_arr) ** 2))
        prior_prob = float(np.mean(y_train.values))
        baseline_brier = float(np.mean((prior_prob - y_test_arr) ** 2))

        # High confidence precision (P > 0.60)
        high_conf_mask = test_probs >= 0.60
        if np.sum(high_conf_mask) > 0:
            high_conf_wins = np.sum(y_test_arr[high_conf_mask] == 1)
            high_conf_wr = (high_conf_wins / np.sum(high_conf_mask)) * 100.0
        else:
            high_conf_wr = 0.0

        # Model acceptance decision
        # Reject if ROC-AUC < 0.52 (no edge over coin flip) or Brier score worse than naive
        is_approved = (roc_auc >= 0.52) and (brier <= baseline_brier)
        if is_approved:
            verdict = "APPROVED (OUT-OF-SAMPLE PREDICTIVE EDGE CONFIRMED)"
        else:
            verdict = "REJECTED (NO STATISTICAL EDGE OVER BASELINE)"

        report = ModelEvaluationReport(
            model_name="QuantLogisticL2",
            version="1.0.0",
            symbol=symbol,
            train_samples=len(X_train),
            test_samples=len(X_test),
            test_accuracy_pct=round(acc, 1),
            test_precision_pct=round(precision, 1),
            test_recall_pct=round(recall, 1),
            test_roc_auc=round(roc_auc, 3),
            test_brier_score=round(brier, 4),
            baseline_brier_score=round(baseline_brier, 4),
            high_confidence_win_rate_pct=round(high_conf_wr, 1),
            feature_importances=model.get_feature_importances(),
            is_approved=is_approved,
            verdict=verdict,
        )

        self._save_model_to_db(report, model)
        return report

    def _save_model_to_db(self, r: ModelEvaluationReport, model: QuantMLClassifier) -> None:
        try:
            query = """
            INSERT INTO ml_models (
                id, model_name, version, target_horizon_days, feature_names_json,
                hyperparameters_json, validation_score, test_score, is_active
            ) VALUES (?, ?, ?, 5, ?, ?, ?, ?, ?);
            """
            m_id = str(uuid.uuid4())
            with self.db.transaction() as cur:
                cur.execute(
                    query,
                    (
                        m_id,
                        r.model_name,
                        r.version,
                        json.dumps(model.feature_names),
                        json.dumps({"lr": model.lr, "l2": model.l2_reg}),
                        r.test_brier_score,
                        r.test_roc_auc,
                        1 if r.is_approved else 0,
                    ),
                )
        except Exception as e:
            logger.error(f"Failed to record ML model in database: {e}")
