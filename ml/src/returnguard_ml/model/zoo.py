"""The candidate models, behind one small interface so the race is fair.

Every candidate gets the same features, the same time folds, the same Optuna
budget and the same metrics. Each wrapper knows three things about its library:
how to encode the features, which settings to search, and how to explain a
prediction with SHAP values.

| Candidate     | Family                    | Categories handled by      | SHAP from       |
|---------------|---------------------------|----------------------------|-----------------|
| Random Forest | bagging: deep trees, vote | integer codes              | `shap` library  |
| LightGBM      | boosting, leaf-wise trees | native pandas categoricals | `pred_contrib`  |
| XGBoost       | boosting, depth-wise      | `enable_categorical`       | `pred_contribs` |
| CatBoost      | boosting, symmetric trees | ordered target statistics  | `ShapValues`    |

Logistic regression and the rule baseline are compared too (in train.py), as
reference points, but they are not candidates for the saved model.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar

import catboost as cb
import lightgbm as lgb
import numpy as np
import optuna
import pandas as pd
import xgboost as xgb
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from returnguard_ml.model.dataset import CATEGORICAL_FEATURES, MODEL_FEATURES, NUMERIC_FEATURES

EARLY_STOPPING_ROUNDS = 200
MAX_TREES = 3000


def _y(df: pd.DataFrame) -> np.ndarray:
    return df["is_fraud"].to_numpy(dtype=int)


class Candidate(ABC):
    """A model family. `fit` with `valid` early-stops; without it, uses `params` as is."""

    name: ClassVar[str]
    model: Any

    def __init__(self, seed: int) -> None:
        self.seed = seed
        self.best_iteration: int | None = None

    @abstractmethod
    def suggest(self, trial: optuna.Trial) -> dict[str, Any]:
        """Settings to search with Optuna."""

    @abstractmethod
    def fit(self, train: pd.DataFrame, valid: pd.DataFrame | None, params: dict[str, Any]) -> None:
        """Train; record `best_iteration` when early stopping was used."""

    @abstractmethod
    def predict(self, df: pd.DataFrame) -> np.ndarray:
        """Raw (uncalibrated) fraud probability per row."""

    @abstractmethod
    def contributions(self, df: pd.DataFrame) -> np.ndarray:
        """SHAP values: one column per feature in MODEL_FEATURES, then the base value."""

    def final_params(self, params: dict[str, Any], n_trees: int | None) -> dict[str, Any]:
        """Settings for the final refit (no early stopping): fix the number of trees."""
        return params if n_trees is None else {**params, "n_estimators": n_trees}


LOGISTIC = "Logistic regression"


# --------------------------------------------------------------------------------------


class LightGBMCandidate(Candidate):
    name = "LightGBM"

    def suggest(self, trial: optuna.Trial) -> dict[str, Any]:
        return {
            "n_estimators": MAX_TREES,
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.1, log=True),
            "num_leaves": trial.suggest_int("num_leaves", 4, 64, log=True),
            "min_child_samples": trial.suggest_int("min_child_samples", 10, 200, log=True),
            "subsample": trial.suggest_float("subsample", 0.5, 1.0),
            "subsample_freq": 1,
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.3, 1.0),
            "reg_lambda": trial.suggest_float("reg_lambda", 1e-3, 30.0, log=True),
            "min_split_gain": trial.suggest_float("min_split_gain", 0.0, 1.0),
        }

    def fit(self, train: pd.DataFrame, valid: pd.DataFrame | None, params: dict[str, Any]) -> None:
        base = {
            "objective": "binary",
            "random_state": self.seed,
            "deterministic": True,
            "force_col_wise": True,
            "n_jobs": 1,
            "verbose": -1,
        }
        self.model = lgb.LGBMClassifier(**{**base, **params})
        if valid is None:
            self.model.fit(train[MODEL_FEATURES], _y(train))
            return
        self.model.fit(
            train[MODEL_FEATURES],
            _y(train),
            eval_X=(valid[MODEL_FEATURES],),
            eval_y=(_y(valid),),
            eval_metric="binary_logloss",  # smooth, so a steadier stopping signal than PR-AUC
            callbacks=[lgb.early_stopping(EARLY_STOPPING_ROUNDS, verbose=False)],
        )
        self.best_iteration = int(self.model.best_iteration_ or params["n_estimators"])

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.model.predict_proba(df[MODEL_FEATURES]))[:, 1]

    def contributions(self, df: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.model.predict(df[MODEL_FEATURES], pred_contrib=True))


class XGBoostCandidate(Candidate):
    name = "XGBoost"

    def suggest(self, trial: optuna.Trial) -> dict[str, Any]:
        return {
            "n_estimators": MAX_TREES,
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.1, log=True),
            "max_depth": trial.suggest_int("max_depth", 2, 8),
            "min_child_weight": trial.suggest_float("min_child_weight", 0.5, 20.0, log=True),
            "subsample": trial.suggest_float("subsample", 0.5, 1.0),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.3, 1.0),
            "reg_lambda": trial.suggest_float("reg_lambda", 1e-3, 30.0, log=True),
            "gamma": trial.suggest_float("gamma", 0.0, 1.0),
        }

    def _new(self, params: dict[str, Any], early_stop: bool) -> xgb.XGBClassifier:
        return xgb.XGBClassifier(
            **params,
            objective="binary:logistic",
            eval_metric="logloss",
            tree_method="hist",
            enable_categorical=True,
            max_cat_to_onehot=8,
            random_state=self.seed,
            n_jobs=1,
            early_stopping_rounds=EARLY_STOPPING_ROUNDS if early_stop else None,
        )

    def fit(self, train: pd.DataFrame, valid: pd.DataFrame | None, params: dict[str, Any]) -> None:
        self.model = self._new(params, early_stop=valid is not None)
        if valid is None:
            self.model.fit(train[MODEL_FEATURES], _y(train), verbose=False)
            return
        self.model.fit(
            train[MODEL_FEATURES],
            _y(train),
            eval_set=[(valid[MODEL_FEATURES], _y(valid))],
            verbose=False,
        )
        self.best_iteration = int(self.model.best_iteration) + 1

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.model.predict_proba(df[MODEL_FEATURES]))[:, 1]

    def contributions(self, df: pd.DataFrame) -> np.ndarray:
        dm = xgb.DMatrix(df[MODEL_FEATURES], enable_categorical=True)
        return np.asarray(self.model.get_booster().predict(dm, pred_contribs=True))


class CatBoostCandidate(Candidate):
    name = "CatBoost"

    @staticmethod
    def _x(df: pd.DataFrame) -> pd.DataFrame:
        # CatBoost wants categories as strings, with missing as its own value.
        x = df[MODEL_FEATURES].copy()
        for col in CATEGORICAL_FEATURES:
            x[col] = x[col].astype(object).where(x[col].notna(), "missing").astype(str)
        return x

    def suggest(self, trial: optuna.Trial) -> dict[str, Any]:
        return {
            "n_estimators": MAX_TREES,
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.1, log=True),
            "depth": trial.suggest_int("depth", 2, 8),
            "l2_leaf_reg": trial.suggest_float("l2_leaf_reg", 0.1, 30.0, log=True),
            "random_strength": trial.suggest_float("random_strength", 0.0, 2.0),
            "rsm": trial.suggest_float("rsm", 0.3, 1.0),  # share of features per split
            "bagging_temperature": trial.suggest_float("bagging_temperature", 0.0, 1.0),
        }

    def fit(self, train: pd.DataFrame, valid: pd.DataFrame | None, params: dict[str, Any]) -> None:
        self.model = cb.CatBoostClassifier(
            **params,
            loss_function="Logloss",
            random_seed=self.seed,
            thread_count=1,
            verbose=0,
            allow_writing_files=False,
            cat_features=list(CATEGORICAL_FEATURES),
        )
        if valid is None:
            self.model.fit(self._x(train), _y(train))
            return
        self.model.fit(
            self._x(train),
            _y(train),
            eval_set=(self._x(valid), _y(valid)),
            early_stopping_rounds=EARLY_STOPPING_ROUNDS,
        )
        self.best_iteration = int(self.model.get_best_iteration()) + 1

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.model.predict_proba(self._x(df)))[:, 1]

    def contributions(self, df: pd.DataFrame) -> np.ndarray:
        pool = cb.Pool(self._x(df), cat_features=list(CATEGORICAL_FEATURES))
        return np.asarray(self.model.get_feature_importance(pool, type="ShapValues"))


class RandomForestCandidate(Candidate):
    name = "Random Forest"

    @staticmethod
    def _x(df: pd.DataFrame) -> pd.DataFrame:
        # scikit-learn trees need numbers: categories become their integer codes.
        # Missing numbers are allowed (scikit-learn 1.4+ learns where to send them).
        x = df[MODEL_FEATURES].copy()
        for col in CATEGORICAL_FEATURES:
            x[col] = x[col].cat.codes.astype(float).replace(-1.0, np.nan)
        return x

    def suggest(self, trial: optuna.Trial) -> dict[str, Any]:
        return {
            "n_estimators": 300,  # more trees never hurts a forest, it only costs time
            "max_depth": trial.suggest_int("max_depth", 3, 16),
            "min_samples_leaf": trial.suggest_int("min_samples_leaf", 1, 50, log=True),
            "max_features": trial.suggest_float("max_features", 0.1, 0.8),
            "class_weight": trial.suggest_categorical("class_weight", [None, "balanced"]),
        }

    def fit(self, train: pd.DataFrame, valid: pd.DataFrame | None, params: dict[str, Any]) -> None:
        # A forest has no early stopping: every tree is grown independently.
        self.model = RandomForestClassifier(**params, random_state=self.seed, n_jobs=-1)
        self.model.fit(self._x(train), _y(train))

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.model.predict_proba(self._x(df)))[:, 1]

    def contributions(self, df: pd.DataFrame) -> np.ndarray:
        import shap  # heavy import, only needed for this candidate

        explainer = shap.TreeExplainer(self.model)
        values = np.asarray(explainer.shap_values(self._x(df), check_additivity=False))
        if values.ndim == 3:  # (rows, features, classes): keep the fraud class
            values = values[:, :, 1]
        base = np.atleast_1d(explainer.expected_value)[-1]
        return np.column_stack([values, np.full(len(df), base)])


CANDIDATES: tuple[type[Candidate], ...] = (
    RandomForestCandidate,
    LightGBMCandidate,
    XGBoostCandidate,
    CatBoostCandidate,
)


# --------------------------------------------------------------------------------------
# Reference model: logistic regression (compared, never chosen)
# --------------------------------------------------------------------------------------


def _logistic_x(df: pd.DataFrame) -> pd.DataFrame:
    x = df[MODEL_FEATURES]
    return x.assign(**{c: x[c].astype(object) for c in CATEGORICAL_FEATURES})


def fit_logistic(train: pd.DataFrame, seed: int) -> Pipeline:
    """A linear model: the honest 'simple ML' baseline between rules and trees."""
    cats = list(CATEGORICAL_FEATURES)
    num_pipe = make_pipeline(SimpleImputer(strategy="median"), StandardScaler())
    cat_pipe = make_pipeline(
        SimpleImputer(strategy="most_frequent"), OneHotEncoder(handle_unknown="ignore")
    )
    prep = ColumnTransformer([("num", num_pipe, NUMERIC_FEATURES), ("cat", cat_pipe, cats)])
    model = Pipeline([("prep", prep), ("lr", LogisticRegression(max_iter=2000, random_state=seed))])
    model.fit(_logistic_x(train), train["is_fraud"].to_numpy(dtype=int))
    return model


def predict_logistic(model: Pipeline, df: pd.DataFrame) -> np.ndarray:
    return np.asarray(model.predict_proba(_logistic_x(df))[:, 1])


class LogisticReference(Candidate):
    """The trained logistic regression behind the Candidate interface, so it can be
    saved like the others and compared in the dashboard. It is never tuned or chosen."""

    name = LOGISTIC

    def __init__(self, pipeline: Pipeline, seed: int) -> None:
        super().__init__(seed)
        self.model = pipeline

    def suggest(self, trial: optuna.Trial) -> dict[str, Any]:
        raise NotImplementedError("logistic regression is a reference, not tuned")

    def fit(self, train: pd.DataFrame, valid: pd.DataFrame | None, params: dict[str, Any]) -> None:
        self.model = fit_logistic(train, self.seed)

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return predict_logistic(self.model, df)

    def contributions(self, df: pd.DataFrame) -> np.ndarray:
        raise NotImplementedError("no SHAP reasons for the logistic reference")
