"""Core machinery for the morphology identifiability experiment."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
import statistics
import sys
from collections import Counter
from pathlib import Path

_ANALYSIS_DIR = Path(__file__).resolve().parents[2]
if str(_ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS_DIR))
from analysis_paths import analysis_root  # noqa: E402

import numpy as np
from scipy import optimize

ANALYSIS_ID = "morphology_identifiability_v1"
POPULATION_CANONICAL = (
    "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5")
R1_CANONICAL = (
    "90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2")
R2_CANONICAL = (
    "e0f9c5a8d053a2d727abfd2ade710bb877283c4523f5089f76116f14c75ee2a8")
CLASS_ORDER = ["ARCH", "BEAM", "BOX_GIRDER", "FRAME", "PLATE_GIRDER", "TRUSS"]
CLASS_INDEX = {name: index for index, name in enumerate(CLASS_ORDER)}
K = len(CLASS_ORDER)
OCV_FEATURES = ["A", "F", "S", "D"]
OCV_IQR_FEATURES = ["A_iqr", "F_iqr", "S_iqr", "D_iqr"]
PRIMARY_FEATURES = ["A_median", "F_median", "S_median", "D_median"]
SECONDARY_FEATURES = ["A_iqr", "F_iqr", "S_iqr", "D_iqr"]
OUTER_FOLDS = 5
INNER_FOLDS = 3
LOGISTIC_GRID = [0.03, 0.1, 0.3, 1.0]
LDA_GRID = [0.0, 0.3, 0.7, 1.0]
PERMUTATION_REPLICATES = 100
BOOTSTRAP_REPLICATES = 2000
MIN_OBSERVATION_THRESHOLDS = [2, 5, 10]


class IdentifiabilityError(RuntimeError):
    pass


def jsonable(value):
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value


def canonical_json(value) -> str:
    return json.dumps(jsonable(value), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(jsonable(value), indent=2, sort_keys=True,
                               ensure_ascii=True) + "\n", encoding="utf-8")


def _display(value) -> str:
    if value is None:
        return "UNAVAILABLE"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if not math.isfinite(value):
            return "UNAVAILABLE"
        return format(value, ".6f")
    return str(value)


def write_csv(path: Path, fieldnames, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames,
                                extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _display(row.get(key)) for key in fieldnames})


def seed_from(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:16], 16)


def _float(value):
    if value is None or str(value).strip() in ("", "UNAVAILABLE"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value):
    if value is None or str(value).strip() in ("", "UNAVAILABLE"):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _median(values):
    values = [float(v) for v in values if v is not None]
    return statistics.median(values) if values else None


def resolve_roots(args) -> dict:
    research = Path(args.research_root).expanduser().resolve()
    return {
        "research_root": research,
        "population_root": research / "data" / "21_corrected_ocv_population",
        "morphology_root": research / "data" / "morphology",
        "r1_root": analysis_root(research) /
                  "r1_observability_coverage_v1",
        "r2_root": analysis_root(research) / "r2_ocv_signatures_v1",
        "platform_root": Path(args.platform_root).expanduser().resolve(),
        "output_root": Path(args.output_dir).expanduser().resolve(),
    }


def verify_population(population: Path) -> dict:
    manifest = json.loads((population / "manifest.json").read_text(
        encoding="utf-8"))
    body = {key: value for key, value in manifest.items()
            if key != "canonical_full_run_sha256"}
    recomputed = sha256_json(body)
    if recomputed != POPULATION_CANONICAL:
        raise IdentifiabilityError("population canonical hash mismatch")
    if manifest.get("status") != "FROZEN":
        raise IdentifiabilityError("population is not FROZEN")
    counts = manifest.get("counts", {})
    for key, expected in (("assets", 238), ("observations", 25887),
                          ("ocv_masks", 16772), ("persistence_series", 186)):
        if counts.get(key) != expected:
            raise IdentifiabilityError(f"population count mismatch: {key}")
    for record in manifest.get("result_file_hashes", []):
        path = population / record["path"]
        if not path.is_file() or file_sha256(path) != record["sha256"]:
            raise IdentifiabilityError(f"result hash mismatch: {record['path']}")
    return {"manifest_sha256": file_sha256(population / "manifest.json"),
            "canonical_full_run_sha256": recomputed, "counts": counts}


def verify_analysis_manifest(root: Path, expected: str, label: str) -> dict:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    body = {key: value for key, value in manifest.items()
            if key not in ("canonical_result_sha256", "manifest_sha256",
                           "paths")}
    recomputed = sha256_json(body)
    if recomputed != expected or recomputed != manifest.get(
            "canonical_result_sha256"):
        raise IdentifiabilityError(f"{label} canonical hash mismatch")
    manifest_body = {key: value for key, value in manifest.items()
                     if key not in ("manifest_sha256", "paths")}
    if sha256_json(manifest_body) != manifest.get("manifest_sha256"):
        raise IdentifiabilityError(f"{label} manifest hash mismatch")
    failures = []
    for name, record in (manifest.get("artifacts") or {}).items():
        path = root / name
        if not path.is_file() or path.stat().st_size != record.get("bytes") \
                or file_sha256(path) != record.get("sha256"):
            failures.append(name)
    for _key, record in (manifest.get("figures") or {}).items():
        path = root / "figures" / record.get("name", "")
        if not path.is_file() or path.stat().st_size != record.get("bytes") \
                or file_sha256(path) != record.get("sha256"):
            failures.append("figures/" + record.get("name", ""))
    validation = json.loads((root / "validation.json").read_text(
        encoding="utf-8"))
    if failures or validation.get("status") != "PASS":
        raise IdentifiabilityError(f"{label} integrity failure")
    return {"manifest_sha256": file_sha256(root / "manifest.json"),
            "canonical_result_sha256": recomputed,
            "artifacts_checked": len(manifest.get("artifacts") or {}),
            "figures_checked": len(manifest.get("figures") or {}),
            "validation_status": validation.get("status"),
            "status": "PASS"}


def load_assets(r2_root: Path) -> tuple[list[dict], dict]:
    with open(r2_root / "asset_signatures.csv", newline="",
              encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != 238:
        raise IdentifiabilityError("R2 asset signatures do not contain 238 assets")
    mapping = json.loads((r2_root / "morphology_mapping.json").read_text(
        encoding="utf-8"))
    assets = []
    for row in rows:
        asset = {
            "asset_id": row["asset_id"],
            "morphology_class": row["morphology_class"],
            "structure_family": row.get("structure_family"),
            "material_class": row.get("material_class"),
            "length_m": _float(row.get("length_m")),
            "bridge_azimuth_deg": _float(row.get("bridge_azimuth_deg")),
            "orbit_direction": row.get("orbit_direction") or "",
            "relative_orbit": row.get("relative_orbit") or "",
            "subswath": row.get("subswath") or "",
            "incidence_mid_deg": _float(row.get("incidence_mid_deg")),
            "support_cells_median": _float(row.get("support_cells_median")),
            "n_total_observations": _int(row.get("n_total_observations")),
            "n_qualified_obs": _int(row.get("n_qualified_obs")),
            "n_full_obs": _int(row.get("n_full_obs")),
            "complete_case": row.get("complete_case") == "true",
            "A_median": _float(row.get("A_median")),
            "F_median": _float(row.get("F_median")),
            "S_median": _float(row.get("S_median")),
            "D_median": _float(row.get("D_median")),
            "A_iqr": _float(row.get("A_iqr")),
            "F_iqr": _float(row.get("F_iqr")),
            "S_iqr": _float(row.get("S_iqr")),
            "D_iqr": _float(row.get("D_iqr")),
        }
        asset["feature_available"] = all(
            asset[name] is not None for name in PRIMARY_FEATURES)
        assets.append(asset)
    classes = Counter(asset["morphology_class"] for asset in assets)
    expected = {"ARCH": 50, "BEAM": 16, "BOX_GIRDER": 22, "FRAME": 50,
                "PLATE_GIRDER": 50, "TRUSS": 50}
    if dict(classes) != expected:
        raise IdentifiabilityError(f"class counts differ: {dict(classes)}")
    return assets, mapping


def primary_cohort(assets: list[dict]) -> list[dict]:
    return [asset for asset in assets if asset["feature_available"]]


def geometry_features(rows, indices, orbit_vocab=None):
    if orbit_vocab is None:
        orbit_vocab = sorted({str(rows[i]["relative_orbit"]) for i in indices})
    columns = []
    names = []
    continuous = []
    for i in indices:
        row = rows[i]
        length = max(float(row["length_m"] or 0.0), 1e-6)
        support = max(float(row["support_cells_median"] or 0.0), 1.0)
        incidence = float(row["incidence_mid_deg"] or 0.0)
        azimuth = float(row["bridge_azimuth_deg"] or 0.0)
        values = [
            ("log_length", math.log(length)),
            ("incidence_mid_deg", incidence),
            ("azimuth_sin2", math.sin(math.radians(2 * azimuth))),
            ("azimuth_cos2", math.cos(math.radians(2 * azimuth))),
            ("log_support_cells", math.log(support)),
            ("direction_desc",
             1.0 if row["orbit_direction"] == "DESCENDING" else 0.0),
            ("subswath_IW2", 1.0 if row["subswath"] == "IW2" else 0.0),
            ("subswath_IW3", 1.0 if row["subswath"] == "IW3" else 0.0),
        ]
        for orbit in orbit_vocab:
            values.append((f"relative_orbit_{orbit}",
                           1.0 if str(row["relative_orbit"]) == orbit else 0.0))
        columns.append([value for _name, value in values])
        if not names:
            names = [name for name, _value in values]
            continuous = [name not in ("direction_desc", "subswath_IW2",
                                       "subswath_IW3")
                          and not name.startswith("relative_orbit_")
                          for name in names]
    return (np.asarray(columns, dtype=float), names, continuous,
            list(orbit_vocab))


def ocv_features(rows, indices, with_iqr):
    feature_names = PRIMARY_FEATURES + (SECONDARY_FEATURES if with_iqr else [])
    columns = [[rows[i][name] for name in feature_names] for i in indices]
    names = OCV_FEATURES + (OCV_IQR_FEATURES if with_iqr else [])
    matrix = np.asarray(columns, dtype=float)
    return matrix, names, [True] * len(names), []


def build_features(rows, indices, feature_set, orbit_vocab=None):
    if feature_set in ("M2", "M4"):
        return ocv_features(rows, indices, with_iqr=feature_set == "M4")
    if feature_set in ("M1", "M3", "M5",
                       "combined_minus_A", "combined_minus_F",
                       "combined_minus_S", "combined_minus_D"):
        geometry, geo_names, geo_continuous, vocab = geometry_features(
            rows, indices, orbit_vocab)
        with_iqr = feature_set == "M5"
        ocv, ocv_names, ocv_continuous, _ = ocv_features(
            rows, indices, with_iqr=with_iqr)
        if feature_set == "M1":
            return geometry, geo_names, geo_continuous, vocab
        if feature_set.startswith("combined_minus_"):
            drop = feature_set.rsplit("_", 1)[-1]
            keep = [i for i, name in enumerate(OCV_FEATURES) if name != drop]
            ocv = ocv[:, keep]
            ocv_names = [OCV_FEATURES[i] for i in keep]
            ocv_continuous = [True] * len(ocv_names)
        matrix = np.column_stack([ocv, geometry])
        return matrix, ocv_names + geo_names, \
            ocv_continuous + geo_continuous, vocab
    if feature_set.startswith("ocv_minus_"):
        drop = feature_set.rsplit("_", 1)[-1]
        keep = [i for i, name in enumerate(OCV_FEATURES) if name != drop]
        matrix = np.asarray([[rows[i][PRIMARY_FEATURES[j]] for j in keep]
                             for i in indices], dtype=float)
        return matrix, [OCV_FEATURES[j] for j in keep], [True] * len(keep), []
    raise IdentifiabilityError(f"unknown feature set: {feature_set}")


class Preprocessor:
    """Training-fold-only imputation and scaling."""

    def __init__(self):
        self.medians = None
        self.means = None
        self.stds = None
        self.continuous = None

    def fit(self, X, continuous):
        X = np.asarray(X, dtype=float)
        self.continuous = np.asarray(continuous, dtype=bool)
        self.medians = np.nanmedian(X, axis=0)
        self.medians = np.where(np.isfinite(self.medians), self.medians, 0.0)
        filled = np.where(np.isnan(X), self.medians[None, :], X)
        self.means = filled.mean(axis=0)
        self.stds = filled.std(axis=0, ddof=0)
        self.stds = np.where(self.stds > 0, self.stds, 1.0)
        return self

    def transform(self, X):
        X = np.asarray(X, dtype=float).copy()
        if X.size == 0:
            return np.empty((0, len(self.medians)))
        X = np.where(np.isnan(X), self.medians[None, :], X)
        scaled = (X - self.means[None, :]) / self.stds[None, :]
        result = X.copy()
        result[:, self.continuous] = scaled[:, self.continuous]
        return result


def class_weights(y):
    counts = np.bincount(y, minlength=K).astype(float)
    n = len(y)
    weights = np.zeros(K, dtype=float)
    present = counts > 0
    weights[present] = n / (K * counts[present])
    return weights


def softmax(logits):
    shifted = logits - logits.max(axis=1, keepdims=True)
    exponent = np.exp(shifted)
    return exponent / exponent.sum(axis=1, keepdims=True)


class MultinomialLogistic:
    def __init__(self, lam):
        self.lam = float(lam)
        self.coefficients = None

    def fit(self, X, y):
        X = np.asarray(X, dtype=float)
        X = np.column_stack([np.ones(len(X)), X])
        n, p = X.shape
        Y = np.zeros((n, K))
        Y[np.arange(n), y] = 1.0
        weights = class_weights(y)[y]
        weights = weights / weights.mean()
        total_weight = weights.sum()
        k_nonref = K - 1
        initial = np.zeros(p * k_nonref)

        def unpack(theta):
            return theta.reshape((p, k_nonref))

        def objective(theta):
            beta = unpack(theta)
            logits = X @ beta
            full = np.column_stack([logits, np.zeros(n)])
            probabilities = softmax(full)
            chosen = np.clip(probabilities[np.arange(n), y], 1e-12, 1.0)
            nll = -np.sum(weights * np.log(chosen)) / total_weight
            penalty = 0.5 * self.lam * np.sum(beta[:-1, :] ** 2)
            residual = probabilities[:, :k_nonref] - Y[:, :k_nonref]
            gradient = X.T @ (residual * weights[:, None]) / total_weight
            gradient[:-1, :] += self.lam * beta[:-1, :]
            return nll + penalty, gradient.ravel()

        result = optimize.minimize(
            objective, initial, jac=True, method="L-BFGS-B",
            options={"maxiter": 150, "ftol": 1e-9, "gtol": 1e-6})
        self.coefficients = unpack(result.x)
        return self

    def predict_proba(self, X):
        X = np.asarray(X, dtype=float)
        X = np.column_stack([np.ones(len(X)), X])
        logits = X @ self.coefficients
        return softmax(np.column_stack([logits, np.zeros(len(X))]))


class ShrinkageLDA:
    def __init__(self, shrinkage):
        self.shrinkage = float(shrinkage)
        self.means = None
        self.priors = None
        self.precision = None
        self.logdet = None

    def fit(self, X, y):
        X = np.asarray(X, dtype=float)
        n, p = X.shape
        means = np.zeros((K, p))
        counts = np.bincount(y, minlength=K)
        scatter = np.zeros((p, p))
        for class_index in range(K):
            subset = X[y == class_index]
            if len(subset) == 0:
                continue
            means[class_index] = subset.mean(axis=0)
            centered = subset - means[class_index]
            scatter += centered.T @ centered
        denominator = max(n - int(np.sum(counts > 0)), 1)
        covariance = scatter / denominator
        target = np.diag(np.diag(covariance))
        covariance = ((1 - self.shrinkage) * covariance +
                      self.shrinkage * target)
        covariance += np.eye(p) * 1e-6
        self.precision = np.linalg.pinv(covariance)
        sign, logdet = np.linalg.slogdet(covariance)
        self.logdet = float(logdet) if sign > 0 else 0.0
        present = counts > 0
        self.priors = np.where(present, 1.0 / max(1, int(np.sum(present))), 0.0)
        self.means = means
        return self

    def predict_proba(self, X):
        X = np.asarray(X, dtype=float)
        scores = np.full((len(X), K), -1e12)
        for class_index in range(K):
            if self.priors[class_index] <= 0:
                continue
            delta = X - self.means[class_index]
            quadratic = np.einsum("ij,jk,ik->i", delta, self.precision, delta)
            scores[:, class_index] = (math.log(self.priors[class_index]) -
                                      0.5 * self.logdet - 0.5 * quadratic)
        return softmax(scores)


class ClassPriorBaseline:
    def fit(self, X, y):
        counts = np.bincount(y, minlength=K).astype(float)
        self.probabilities = counts / counts.sum()
        return self

    def predict_proba(self, X):
        return np.tile(self.probabilities, (len(X), 1))


def stratified_folds(labels, n_splits, seed_material):
    labels = list(labels)
    rng = random.Random(seed_from(seed_material))
    folds = [[] for _ in range(n_splits)]
    for class_name in sorted(set(labels)):
        indices = [i for i, label in enumerate(labels) if label == class_name]
        rng.shuffle(indices)
        for position, index in enumerate(indices):
            folds[position % n_splits].append(index)
    return [sorted(fold) for fold in folds]


def outer_fold_pairs(labels, n_splits, seed_material):
    folds = stratified_folds(labels, n_splits, seed_material)
    pairs = []
    for fold_index in range(n_splits):
        test = folds[fold_index]
        train = [i for j, fold in enumerate(folds) if j != fold_index
                 for i in fold]
        pairs.append((sorted(train), sorted(test)))
    return pairs, folds


def fit_predict(rows, train_indices, test_indices, feature_set, model_type,
                hyperparameter, orbit_vocab=None):
    X_raw, names, continuous, vocab = build_features(
        rows, train_indices, feature_set, orbit_vocab)
    X_test_raw, _test_names, _test_cont, _ = build_features(
        rows, test_indices, feature_set, vocab)
    preprocessor = Preprocessor().fit(X_raw, continuous)
    X_train = preprocessor.transform(X_raw)
    X_test = preprocessor.transform(X_test_raw)
    y_train = np.asarray([CLASS_INDEX[rows[i]["morphology_class"]]
                          for i in train_indices])
    if len(test_indices) == 0:
        return np.zeros((0, K)), {"feature_names": names,
                                  "orbit_vocab": vocab, "model": None}
    if model_type == "logistic":
        model = MultinomialLogistic(hyperparameter).fit(X_train, y_train)
    elif model_type == "lda":
        model = ShrinkageLDA(hyperparameter).fit(X_train, y_train)
    else:
        raise IdentifiabilityError(f"unknown model type: {model_type}")
    return model.predict_proba(X_test), {
        "feature_names": names, "orbit_vocab": vocab, "model": model}


def select_hyperparameter(rows, train_indices, labels, feature_set, model_type,
                          grid, seed_material):
    y_train = np.asarray([CLASS_INDEX[labels[i]] for i in train_indices])
    inner_folds = stratified_folds(list(y_train), INNER_FOLDS,
                                   f"{seed_material}|inner")
    best = None
    for parameter in grid:
        losses = []
        for inner_test_local in inner_folds:
            inner_test_set = set(inner_test_local)
            inner_train_local = [i for i in range(len(train_indices))
                                 if i not in inner_test_set]
            inner_train = [train_indices[i] for i in inner_train_local]
            inner_test = [train_indices[i] for i in inner_test_local]
            probabilities, _ = fit_predict(
                rows, inner_train, inner_test, feature_set, model_type,
                parameter)
            y_inner = np.asarray([CLASS_INDEX[labels[i]] for i in inner_test])
            losses.append(log_loss(y_inner, probabilities))
        mean_loss = float(np.mean(losses))
        if best is None or mean_loss < best["mean_inner_log_loss"]:
            best = {"hyperparameter": parameter,
                    "mean_inner_log_loss": mean_loss}
    return best


def cross_validate(rows, feature_set, model_type, grid, outer_pairs,
                   seed_material, labels=None):
    if labels is None:
        labels = [row["morphology_class"] for row in rows]
    n = len(rows)
    probabilities = np.zeros((n, K))
    selected = []
    coefficient_records = []
    for fold_index, (train, test) in enumerate(outer_pairs):
        if model_type == "prior":
            y_train = np.asarray([CLASS_INDEX[labels[i]] for i in train])
            model = ClassPriorBaseline().fit(None, y_train)
            probabilities[test] = model.predict_proba(np.zeros((len(test), 1)))
            selected.append({"fold": fold_index, "hyperparameter": None})
            continue
        choice = select_hyperparameter(
            rows, train, labels, feature_set, model_type, grid,
            f"{seed_material}|outer{fold_index}")
        fold_probabilities, info = fit_predict(
            rows, train, test, feature_set, model_type,
            choice["hyperparameter"])
        probabilities[test] = fold_probabilities
        selected.append({"fold": fold_index,
                         "hyperparameter": choice["hyperparameter"],
                         "mean_inner_log_loss": choice["mean_inner_log_loss"]})
        if getattr(info["model"], "coefficients", None) is not None:
            coefficient_records.append({
                "fold": fold_index,
                "feature_names": info["feature_names"],
                "coefficients": info["model"].coefficients.tolist()})
    y = np.asarray([CLASS_INDEX[labels[i]] for i in range(n)])
    return {
        "probabilities": probabilities,
        "metrics": classification_metrics(y, probabilities),
        "selected_hyperparameters": selected,
        "fold_metrics": [
            {"fold": fold_index,
             **classification_metrics(
                 np.asarray([CLASS_INDEX[labels[i]] for i in test]),
                 probabilities[test])}
            for fold_index, (_train, test) in enumerate(outer_pairs)],
        "coefficient_records": coefficient_records,
    }


def one_hot(y):
    result = np.zeros((len(y), K))
    result[np.arange(len(y)), y] = 1.0
    return result


def log_loss(y, probabilities):
    chosen = np.clip(probabilities[np.arange(len(y)), y], 1e-15, 1.0)
    return float(-np.mean(np.log(chosen)))


def calibration_metrics(y, probabilities):
    confidence = probabilities.max(axis=1)
    predictions = probabilities.argmax(axis=1)
    correct = (predictions == y).astype(float)
    bins = np.linspace(0.0, 1.0, 11)
    reliability = []
    ece = 0.0
    for index in range(10):
        low, high = bins[index], bins[index + 1]
        mask = (confidence >= low) & (
            confidence < high if index < 9 else confidence <= high)
        count = int(mask.sum())
        if count == 0:
            reliability.append({"low": float(low), "high": float(high),
                                "count": 0, "mean_confidence": None,
                                "accuracy": None})
            continue
        mean_confidence = float(confidence[mask].mean())
        accuracy = float(correct[mask].mean())
        ece += (count / len(y)) * abs(accuracy - mean_confidence)
        reliability.append({"low": float(low), "high": float(high),
                            "count": count,
                            "mean_confidence": mean_confidence,
                            "accuracy": accuracy})
    return {"ece": float(ece), "bins": reliability}


def classification_metrics(y, probabilities):
    y = np.asarray(y, dtype=int)
    probabilities = np.asarray(probabilities, dtype=float)
    if probabilities.shape[1] != K:
        raise IdentifiabilityError("invalid probability matrix")
    if not np.all(np.isfinite(probabilities)):
        raise IdentifiabilityError("non-finite probability")
    if not np.allclose(probabilities.sum(axis=1), 1.0, atol=1e-8):
        raise IdentifiabilityError("probabilities do not sum to one")
    predictions = probabilities.argmax(axis=1)
    confusion = np.zeros((K, K), dtype=int)
    for truth, predicted in zip(y, predictions):
        confusion[truth, predicted] += 1
    present = [i for i in range(K) if np.sum(y == i) > 0]
    recalls = {}
    f1s = []
    for class_index in present:
        true_positive = confusion[class_index, class_index]
        support = confusion[class_index].sum()
        predicted_count = confusion[:, class_index].sum()
        recalls[CLASS_ORDER[class_index]] = (
            true_positive / support if support else None)
        precision = true_positive / predicted_count if predicted_count else 0.0
        recall = true_positive / support if support else 0.0
        f1s.append(2 * precision * recall / (precision + recall)
                   if (precision + recall) > 0 else 0.0)
    balanced_accuracy = float(np.mean(list(recalls.values()))) if recalls else None
    macro_f1 = float(np.mean(f1s)) if f1s else None
    top2 = float(np.mean([y[i] in np.argsort(probabilities[i])[-2:]
                          for i in range(len(y))]))
    brier = float(np.mean(np.sum((probabilities - one_hot(y)) ** 2, axis=1)))
    calibration = calibration_metrics(y, probabilities)
    return {
        "n": len(y),
        "balanced_accuracy": balanced_accuracy,
        "macro_f1": macro_f1,
        "top2_accuracy": top2,
        "log_loss": log_loss(y, probabilities),
        "multiclass_brier": brier,
        "per_class_recall": recalls,
        "confusion_matrix": confusion.tolist(),
        "present_classes": [CLASS_ORDER[i] for i in present],
        "ece_10bin": calibration["ece"],
        "reliability_bins": calibration["bins"],
        "predicted_class_counts": {
            CLASS_ORDER[i]: int((predictions == i).sum()) for i in range(K)},
    }


def bootstrap_metric(y, probabilities, metric_name, seed_material,
                     replicates=BOOTSTRAP_REPLICATES):
    rng = np.random.default_rng(seed_from(seed_material))
    values = []
    n = len(y)
    for _ in range(replicates):
        indices = rng.integers(0, n, size=n)
        metrics = classification_metrics(y[indices], probabilities[indices])
        value = metrics[metric_name]
        if value is not None:
            values.append(float(value))
    if not values:
        return {"mean": None, "low": None, "high": None}
    values.sort()
    return {"mean": float(np.mean(values)),
            "low": float(values[int(0.025 * (len(values) - 1))]),
            "high": float(values[int(0.975 * (len(values) - 1))]),
            "replicates": replicates}


def bootstrap_delta(y, probabilities_a, probabilities_b, metric_name,
                    seed_material, replicates=BOOTSTRAP_REPLICATES):
    rng = np.random.default_rng(seed_from(seed_material))
    values = []
    n = len(y)
    for _ in range(replicates):
        indices = rng.integers(0, n, size=n)
        metrics_a = classification_metrics(y[indices], probabilities_a[indices])
        metrics_b = classification_metrics(y[indices], probabilities_b[indices])
        if metrics_a[metric_name] is not None and \
                metrics_b[metric_name] is not None:
            values.append(float(metrics_a[metric_name] -
                                metrics_b[metric_name]))
    if not values:
        return {"difference": None, "low": None, "high": None}
    values.sort()
    return {"difference": float(np.mean(values)),
            "low": float(values[int(0.025 * (len(values) - 1))]),
            "high": float(values[int(0.975 * (len(values) - 1))]),
            "replicates": replicates}
