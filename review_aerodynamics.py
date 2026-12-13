"""Compare the archived simulation with UIUC parent runs and build a hub-transition study."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from main import build_artifacts, dump, publish
from src.archive_data import load_thin_electric
from src.core import ROOT
from src.engineering import aerodynamic_screen


def measured_at(frame, rpm, advance):
    """Interpolate within each measured run and then between bracketing RPMs."""
    samples = []
    for source, run in frame.groupby("source"):
        run = run.sort_values("J")
        if run.J.iloc[0] <= advance <= run.J.iloc[-1]:
            samples.append((int(run.rpm.iloc[0]), source, *[float(np.interp(advance, run.J, run[key]))
                                                            for key in ("CT", "CP")]))
    low = max((entry for entry in samples if entry[0] <= rpm), default=None)
    high = min((entry for entry in samples if entry[0] >= rpm), default=None)
    if low is None or high is None:
        raise ValueError("The requested operating point lacks measured bracketing runs.")
    weight = (rpm-low[0])/(high[0]-low[0]) if high[0] != low[0] else 0.
    coefficients = (1-weight)*np.array(low[2:]) + weight*np.array(high[2:])
    return coefficients, [low[1], high[1]]


def hub_study(design, sections):
    """Keep all modelled blade stations and add inboard loft stations for the smaller hub."""
    root = pd.DataFrame([
        (.064, .065, 15., .30, 0.),
        (.087, .075, 23., .29, 0.),
        (.120, .100, 33., .285, 0.),
    ], columns=sections.columns)
    revised = pd.concat([root, sections], ignore_index=True)
    concept = {key: design[key] for key in (
        "diameter_mm", "requested_diameter_mm", "rpm", "air_speed_m_s", "blades",
        "target_thrust_N", "diameter_fallback", "bore_radius_mm",
    )}
    concept.update(
        parent_design_id=design["design_id"], hub_radius_mm=18.0, hub_height_mm=13.0,
        thrust_screen_pass=False, acceptance="unsupported",
        source_scope="Hub transition study using the archived blade stations and a trial inboard loft",
    )
    concept["design_id"] = hashlib.sha256(
        json.dumps(concept, sort_keys=True).encode() + revised.to_csv(index=False).encode()
    ).hexdigest()[:12]
    return concept, revised


def run():
    output = ROOT/"outputs"/"archive"
    design = json.loads((output/"optimised_propeller.json").read_bytes())
    sections = pd.read_csv(output/"optimised_blade_sections.csv")
    frame, geometries, _ = load_thin_electric(ROOT/"data"/"raw")
    parents = json.loads(design["weights"])
    point = design["J"]
    rpm = design["rpm"]
    rho = 1.225
    comparisons = []
    for name in parents:
        diameter, _, geometry = geometries[name]
        parent_rows = frame[frame.propeller == name]
        measured, sources = measured_at(parent_rows, rpm, point)
        path = ROOT/"data/raw/apc"/parent_rows.geometry_source.iloc[0]
        tokens = next(line.split() for line in path.read_text(encoding="latin1").splitlines()
                      if line.strip().startswith("HUBRAD:"))
        hub = float(tokens[1])*25.4
        d = diameter/1000
        n = rpm/60
        screen, _ = aerodynamic_screen(
            dict(design, diameter_mm=diameter, hub_radius_mm=hub, air_speed_m_s=point*n*d),
            pd.DataFrame(geometry, columns=sections.columns),
        )
        simulation = np.array([screen["thrust_N"]/(rho*n**2*d**4), screen["shaft_power_W"]/(rho*n**3*d**5)])
        comparisons.append({
            "product": name, "apc_file": path.name, "apc_hub_diameter_mm": 2*hub,
            "uiuc_runs": sources, "interpolated_measured_CT_CP": measured.tolist(),
            "assumed_polar_CT_CP": simulation.tolist(),
            "relative_error_percent_CT_CP": (100*(simulation-measured)/measured).tolist(),
        })
    concept, revised = hub_study(design, sections)
    baseline, span = aerodynamic_screen(design, sections)
    revised_screen, _ = aerodynamic_screen(concept, revised)
    study = {
        "parent_design_id": design["design_id"], "study_id": concept["design_id"],
        "operating_point": {"rpm": rpm, "J": point, "air_speed_m_s": design["air_speed_m_s"]},
        "archived_hub_diameter_mm": 2*design["hub_radius_mm"],
        "trial_hub_diameter_mm": 2*concept["hub_radius_mm"],
        "parent_comparison": comparisons,
        "tested_polar_sensitivity": [
            {"zero_lift_deg": alpha, "profile_drag": drag,
             "predicted_thrust_N": aerodynamic_screen(design, sections, zero_lift_deg=alpha,
                                                      profile_drag=drag)[0]["thrust_N"]}
            for alpha, drag in [(-1., .025), (-2., .018), (-3., .013)]
        ],
        "exposed_blade_baseline_thrust_N": baseline["thrust_N"],
        "exposed_blade_trial_thrust_N": revised_screen["thrust_N"],
        "baseline_reynolds_min_max": [float(span.reynolds.min()), float(span.reynolds.max())],
        "limitations": "Assumed airfoil polars, uniform induction, no tip-loss calibration or hub/nacelle flow model. "
                       "The trial hub and root dimensions have no airframe fit or structural verification.",
    }
    target = output/"aerodynamic_review"
    target.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=target) as tmp:
        stage = Path(tmp)
        build_artifacts(concept, revised, stage)
        dump(stage/"aerodynamic_review.json", study)
        for artifact in stage.iterdir():
            publish(artifact, target/artifact.name)
    print(json.dumps(study, indent=2))


if __name__ == "__main__":
    run()
