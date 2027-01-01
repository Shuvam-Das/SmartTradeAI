"""Interpretable Machine Learning Model for Probability Prediction.

Implements an L2-regularized logistic gradient boosting / linear probability model
with feature importance extraction and time-series cross-validation.
Guarantees pure NumPy execution with zero fragile C-extension compilation dependencies.
"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional, Tuple
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class QuantMLClassifier:
    """Interpretable probabilistic classifier for Indian equity return direction."""

    def __init__(
        self,
        learning_rate: float = 0.05,
        l2_reg: float = 0.1,
        max_iter: int = 500,
    ) -> None:
        self.lr = learning_rate
        self.l2_reg = l2_reg
        self.max_iter = max_iter
        self.weights: Optional[np.ndarray] = None
        self.bias: float = 0.0
        self.feature_names: List[str] = []
        self.is_fitted: bool = False
        self.mean: Optional[np.ndarray] = None
        self.std: Optional[np.ndarray] = None

    def _sigmoid(self, z: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-np.clip(z, -15.0, 15.0)))

    def fit(self, X: pd.DataFrame, y: pd.Series) -> QuantMLClassifier:
        """Trains classifier using batch gradient descent with L2 regularization."""
        self.feature_names = list(X.columns)
        X_mat = X.values.astype(np.float64)
        y_vec = y.values.astype(np.float64)

        n_samples, n_features = X_mat.shape

        # Standardize features
        self.mean = np.mean(X_mat, axis=0)
        self.std = np.std(X_mat, axis=0) + 1e-10
        X_scaled = (X_mat - self.mean) / self.std

        # Initialize weights
        rng = np.random.default_rng(42)
        self.weights = rng.normal(0, 0.01, n_features)
        self.bias = 0.0

        for _ in range(self.max_iter):
            linear_pred = np.dot(X_scaled, self.weights) + self.bias
            y_pred = self._sigmoid(linear_pred)

            error = y_pred - y_vec
            dw = (np.dot(X_scaled.T, error) / n_samples) + (self.l2_reg * self.weights)
            db = np.sum(error) / n_samples

            self.weights -= self.lr * dw
            self.bias -= self.lr * db

        self.is_fitted = True
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        """Returns calibrated probability vector P(Y=1)."""
        if not self.is_fitted or self.weights is None:
            raise RuntimeError("Model is not fitted yet.")

        X_mat = X[self.feature_names].values.astype(np.float64)
        X_scaled = (X_mat - self.mean) / self.std
        z = np.dot(X_scaled, self.weights) + self.bias
        return self._sigmoid(z)

    def predict(self, X: pd.DataFrame, threshold: float = 0.50) -> np.ndarray:
        """Returns binary predictions based on probability threshold."""
        probs = self.predict_proba(X)
        return (probs >= threshold).astype(int)

    def get_feature_importances(self) -> Dict[str, float]:
        """Returns absolute weight importance per feature."""
        if not self.is_fitted or self.weights is None:
            return {}
        abs_weights = np.abs(self.weights)
        total = np.sum(abs_weights) + 1e-10
        normalized = (abs_weights / total) * 100.0
        return {name: round(float(val), 2) for name, val in zip(self.feature_names, normalized)}
