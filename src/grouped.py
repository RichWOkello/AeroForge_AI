"""Grouped validation and explicitly provisional inverse design for archival data."""
import hashlib
import json
from itertools import product

import numpy as np
import pandas as pd
from scipy.stats import qmc
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold, LeaveOneGroupOut
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler

from src.core import FEATURES, TARGET, features, physics


def estimators():
    return {
        "mean": DummyRegressor(),
        "linear": make_pipeline(StandardScaler(), Ridge(alpha=3)),
        "quadratic": make_pipeline(StandardScaler(), PolynomialFeatures(2, include_bias=False), Ridge(alpha=15)),
        **{
            f"extra_trees_leaf_{leaf}": ExtraTreesRegressor(
                n_estimators=100, min_samples_leaf=leaf, n_jobs=1, random_state=42
            )
            for leaf in (2, 6, 16)
        },
    }


def errors(frame, predicted):
    absolute = np.abs(frame[TARGET].to_numpy() - predicted)
    group_means = pd.DataFrame(absolute).groupby(frame.propeller.to_numpy()).mean()
    return {
        name: {
            "MAE": float(absolute[:, i].mean()),
            "RMSE": float(np.sqrt(np.mean(absolute[:, i] ** 2))),
            "design_macro_MAE": float(group_means[i].mean()),
        }
        for i, name in enumerate(TARGET)
    }


def select(frame):
    groups = frame.propeller
    scores = {}
    for name, model in estimators().items():
        predictions = np.zeros((len(frame), 2))
        for train, test in GroupKFold(min(4, groups.nunique())).split(frame, groups=groups):
            model.fit(frame.iloc[train][FEATURES], frame.iloc[train][TARGET])
            predictions[test] = model.predict(frame.iloc[test][FEATURES])
        metrics = errors(frame, predictions)
        scores[name] = sum(metrics[k]["design_macro_MAE"] / scale for k, scale in zip(TARGET, (.1, .05)))
    return min(scores, key=scores.get), scores


def grouped_validation(frame):
    """Keep every run of a design together, and hold out complete families and volumes."""
    if frame.groupby("propeller").family.nunique().max() != 1:
        raise ValueError("Design identity crosses incompatible family labels.")
    summaries = {}
    all_predictions = []
    for level in ("propeller", "family", "volume"):
        groups = frame[level]
        if groups.nunique() < 2:
            summaries[level] = {"status": "requires at least two groups"}
            continue
        splitter = GroupKFold(min(6, groups.nunique())) if level == "propeller" else LeaveOneGroupOut()
        choices = []
        predictions = np.zeros((len(frame), 2))
        baseline = np.zeros_like(predictions)
        for train, test in splitter.split(frame, groups=groups):
            held = frame.iloc[test]
            fitting = frame.iloc[train]
            fitting = fitting[~fitting.propeller.isin(held.propeller)]
            name, scores = select(fitting)
            fitting_x, fitting_y = fitting[FEATURES], fitting[TARGET]
            predictions[test] = estimators()[name].fit(fitting_x, fitting_y).predict(held[FEATURES])
            baseline[test] = estimators()["mean"].fit(fitting_x, fitting_y).predict(held[FEATURES])
            choices.append({"groups": sorted(map(str, held[level].unique())), "model": name, "inner_scores": scores})
        summaries[level] = {"model": errors(frame, predictions), "mean_baseline": errors(frame, baseline), "folds": choices}
        details = frame[["propeller", "family", "volume", "source", "J", "rpm", "CT", "CP"]].copy()
        details[["CT_pred", "CP_pred"]] = predictions
        details["holdout"] = level
        all_predictions.append(details)

    # Independent split conformal scores are maxima over each withheld target-family design.
    target = frame[frame.family == "APC Thin Electric"]
    names = np.array(sorted(target.propeller.unique()))
    calibration_count = min(9, max(0, len(names) - 8))
    calibration_names = np.random.default_rng(2026).permutation(names)[:calibration_count]
    calibration = target[target.propeller.isin(calibration_names)]
    fit = frame[~frame.propeller.isin(calibration_names)]
    name, scores = select(fit)
    model = estimators()[name].fit(fit[FEATURES], fit[TARGET])
    bound = None
    if calibration_count >= 9:
        prediction = model.predict(calibration[FEATURES])
        score = np.column_stack((prediction[:, 0]-calibration.CT, calibration.CP-prediction[:, 1]))
        maxima = pd.DataFrame(np.maximum(score, 0)).groupby(calibration.propeller.to_numpy()).max()
        joint = (maxima / [.1, .05]).max(axis=1).to_numpy()
        order = int(np.ceil((len(joint) + 1) * .9))
        bound = (np.array([.1, .05]) * np.sort(joint)[order-1]).tolist()
    return model, {
        "selected_model": name, "inner_scores": scores, "validation": summaries,
        "group_bound_CT_lower_CP_upper": bound, "calibration_designs": calibration_names.tolist(),
        "calibration_note": "Split conformal 90% joint one-sided bound under exchangeable Thin Electric design groups; does not certify interpolated geometry or diameter proxies.",
        "fit_designs": sorted(fit.propeller.unique()),
    }, pd.concat(all_predictions, ignore_index=True)


def search(frame, geometry, model, metrics, diameter_mm=345, rpm=6000, speed=10, thrust_min=5):
    """Screen new convex planforms using source designs with joint RPM and J support."""
    if not np.isfinite([diameter_mm, rpm, speed, thrust_min]).all() or min(diameter_mm, rpm, speed, thrust_min) <= 0:
        raise ValueError("Use finite positive inputs for forward-flight screening.")
    j = speed / (rpm / 60 * diameter_mm / 1000)
    result = {"requested_diameter_mm": diameter_mm, "rpm": rpm, "air_speed_m_s": speed,
              "target_thrust_N": thrust_min, "blades": 2, "J": j,
              "minimum_CT_at_standard_density": thrust_min / (1.225 * (rpm/60)**2 * (diameter_mm/1000)**4),
              "acceptance": "unsupported", "thrust_screen_pass": False, "diameter_fallback": False}
    supported = []
    for name, rows in frame[frame.propeller.isin(geometry)].groupby("propeller"):
        valid_rpm = [group.rpm.iloc[0] for _, group in rows.groupby("source")
                     if group.J.min() <= j <= group.J.max()]
        if valid_rpm and min(valid_rpm) <= rpm <= max(valid_rpm):
            supported.append(name)
    bracket = []
    low = [name for name in supported if geometry[name][0] <= diameter_mm]
    high = [name for name in supported if geometry[name][0] >= diameter_mm]
    if low and high:
        lower = max(geometry[name][0] for name in low)
        upper = min(geometry[name][0] for name in high)
        low = [name for name in low if geometry[name][0] == lower]
        high = [name for name in high if geometry[name][0] == upper]
        supported = sorted(set(low + high))
    for a, b in product(low, high):
        da, db = geometry[a][0], geometry[b][0]
        blend = (diameter_mm-da)/(db-da) if da != db else 0
        bracket.append(np.array([(1-blend)*(x == a) + blend*(x == b) for x in supported]))
    if not bracket:
        result["reason"] = "No geometries bracket diameter with jointly bracketed advance ratio and RPM."
        return result, None, pd.DataFrame()
    bracket = np.unique(bracket, axis=0)
    if len(bracket) > 1:
        grid = qmc.Sobol(d=len(bracket), scramble=True, seed=42).random_base2(11)
        grid = -np.log(grid)
        blends = np.vstack((bracket, (grid / grid.sum(axis=1, keepdims=True)) @ bracket))
    else:
        blends = bracket
    profiles = np.einsum("ij,jkl->ikl", blends, np.array([geometry[name][2] for name in supported]))
    pitch = blends @ np.array([geometry[name][1] for name in supported])
    xs = pd.DataFrame([features(diameter_mm, p, g, rpm, j) for p, g in zip(pitch, profiles)])
    target = frame[(frame.family == 'APC Thin Electric') & frame.propeller.isin(metrics['fit_designs'])]
    # Distance in joint normalized geometry and operating space, descriptive only.
    scale = (target[FEATURES].quantile(.95) - target[FEATURES].quantile(.05)).replace(0, 1)
    from sklearn.neighbors import NearestNeighbors
    nearest = NearestNeighbors(n_neighbors=1).fit(target[FEATURES] / scale)
    distances = nearest.kneighbors(xs[FEATURES] / scale)[0][:, 0]
    bound = metrics["group_bound_CT_lower_CP_upper"]
    rows = []
    for i, (ct, cp) in enumerate(model.predict(xs[FEATURES])):
        if not (ct > 0 and cp > 0):
            continue
        values = physics(ct, cp, diameter_mm, rpm, speed)
        if not 0 < values["efficiency"] <= 1:
            continue
        conservative = physics(max(0, ct-bound[0]), cp+bound[1], diameter_mm, rpm, speed) if bound else None
        weights = {name: float(w) for name, w in zip(supported, blends[i]) if w > 1e-12}
        rows.append(dict(index=i, CT=ct, CP=cp, pitch_ratio=pitch[i], **values,
                         conservative_thrust_N=conservative["thrust_N"] if conservative else None,
                         geometry_operating_distance=distances[i], weights=json.dumps(weights, sort_keys=True)))
    candidates = pd.DataFrame(rows)
    if candidates.empty:
        result["reason"] = "No physically admissible model predictions."
        return result, None, candidates
    if bound:
        admissible = candidates[candidates.conservative_thrust_N >= thrust_min]
    else:
        admissible = candidates.iloc[0:0]
    if not admissible.empty:
        selected = admissible.sort_values(["power_W", "geometry_operating_distance"]).iloc[0]
    else:
        selected = candidates.sort_values(
            ["conservative_thrust_N" if bound else "thrust_N", "power_W"], ascending=[False, True]
        ).iloc[0]
    result.update(selected.drop("index").to_dict(), diameter_mm=diameter_mm)
    result.update(
        reason="The UIUC test diameters and manufacturer geometry revision are unverified, so the requested design remains unsupported.",
        provisional_thrust_screen_pass=not admissible.empty, supported_parent_designs=supported,
        hub_radius_mm=diameter_mm*.095, hub_height_mm=diameter_mm*.045, bore_radius_mm=diameter_mm*.014,
        section_profile="UIUC E63 and NACA 4412 reference coordinates blended using APC station metadata; exact APC mold surface unverified",
        novel_planform=bool(len(json.loads(selected.weights)) > 1),
        status="Exploratory manufacturer-geometry proxy",
    )
    profile = profiles[int(selected["index"])]
    result["design_id"] = hashlib.sha256(json.dumps(result, sort_keys=True).encode() + profile.tobytes()).hexdigest()[:12]
    return result, pd.DataFrame(profile, columns=["r_over_R", "chord_over_R", "twist_deg", "thickness_ratio", "apc12_weight"]), candidates
