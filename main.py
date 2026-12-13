"""Execute the preview or the archival engineering pipeline."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
import shutil

import joblib
import pandas as pd

from src.core import ROOT, load_data, optimise, train
from src.geometry import build
from src.engineering import aerodynamic_screen, manufacturing_screen, structural_screen
from src.mount import mount_spec


def dump(path, payload):
    path.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")


def publish(source, target):
    # Create the final file in its destination directory so it inherits workspace access.
    staging = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        shutil.copyfile(source, staging)
        staging.replace(target)
    finally:
        staging.unlink(missing_ok=True)


def build_artifacts(design, sections, destination, standalone=None):
    """Build from the same station rows used by the model and export a viewer."""
    build_report = build(design, sections, destination, ROOT/"data/raw")
    dump(destination/"optimised_propeller.json", design)
    dump(destination/"cad_verification.json", build_report)
    dump(destination/"aircraft_mount.json", mount_spec(design))
    sections.to_csv(destination/"optimised_blade_sections.csv", index=False)
    aero, span = aerodynamic_screen(design, sections)
    payload = json.loads((destination/"section_points.json").read_bytes())
    dump(destination/"engineering_screen.json", {
        "design_id": design["design_id"], "aerodynamic_simulation": aero,
        "structural_screen": structural_screen(design, payload["profiles"], span, density=1700),
        "manufacturing_concept": manufacturing_screen(build_report, design, stock_allowance_mm=3),
    })
    subprocess.run([sys.executable, str(ROOT/"render.py"), str(destination)], check=True)
    if standalone:
        subprocess.run([sys.executable, str(ROOT/"web_view.py"), str(destination), str(standalone)], check=True)
    return build_report


def run(args):
    raw = ROOT/"data/raw"
    output = ROOT/"outputs"/"archive" if args.full else ROOT/"outputs"
    output.mkdir(parents=True, exist_ok=True)
    if args.full:
        from src.archive_data import inventory_volumes, load_thin_electric
        from src.grouped import grouped_validation, search

        v1 = sorted((raw/"uiuc").glob("**/volume-1/data"))
        if len(v1) != 1:
            raise ValueError("Full mode requires the verified UIUC archive with exactly one Volume 1 data folder.")
        measurements, _ = load_data(v1[0])
        measurements = measurements.assign(
            propeller="apcsf_" + measurements.propeller, volume=1, blades=2,
            family="APC Slow Flyer", diameter_basis="nominal product code",
            source_url="https://m-selig.ae.illinois.edu/props/volume-1/data/" + measurements.source,
            geometry_source="apcsf_" + measurements.propeller + "_geom.txt",
        )
        thin, geometry, audit = load_thin_electric(raw)
        audit["volume_1"] = {
            "matches": int(measurements.propeller.nunique()), "runs": int(measurements.source.nunique()),
            "observations": len(measurements), "geometry_identity": "UIUC exact geometry/run identifier",
        }
        audit["archive_volume_inventory"] = inventory_volumes(raw)
        for publisher in ("uiuc", "apc"):
            audit[publisher + "_archive"] = json.loads((raw/f"{publisher}_archive.json").read_text(encoding="utf-8"))
        measurements = pd.concat([measurements, thin], ignore_index=True)
        model, metrics, predictions = grouped_validation(measurements)
        design, sections, candidates = search(measurements, geometry, model, metrics, args.diameter, args.rpm, args.speed, args.thrust)
        metrics["source_scope"] = "UIUC Volumes 1 and 4 measurements with separately identified APC geometry proxies"
        metrics["join_audit"] = audit
    else:
        preview = ROOT/"data/preview"
        if not any(preview.glob("*.txt")):
            raise ValueError("Preview input files are local. Acquire the public source archives with "
                             "python download_data.py, then run python main.py --full.")
        measurements, geometry = load_data(preview)
        model, metrics, predictions = train(measurements)
        design, sections, candidates = optimise(measurements, geometry, model, metrics, args.diameter, args.rpm, args.speed, args.thrust)
        metrics["source_scope"] = "UIUC Volume 1 transcribed preview"
    metrics.update(rows=len(measurements), designs=int(measurements.propeller.nunique()), runs=int(measurements.source.nunique()))
    metrics["dataset_sha256"] = hashlib.sha256(measurements.to_csv(index=False).encode()).hexdigest()
    design.update(dataset_sha256=metrics["dataset_sha256"], model=metrics["selected_model"], source_scope=metrics["source_scope"])
    with TemporaryDirectory(dir=output) as stage:
        folder = Path(stage)
        dump(folder/"metrics.json", metrics)
        dump(folder/"optimised_propeller.json", design)
        for name, frame in (("measurements", measurements), ("heldout_predictions", predictions), ("candidates", candidates)):
            frame.to_csv(folder/f"{name}.csv", index=False)
        joblib.dump(model, folder/"model.joblib")
        if sections is not None:
            build_artifacts(design, sections, folder, folder/"index.html")
            publish(folder/"index.html", ROOT/"web"/("archive.html" if args.full else "index.html"))
            (folder/"index.html").unlink()
        elif args.full:
            for artifact in ("propeller.step", "propeller.stl", "propeller.glb", "section_points.json", "cad_verification.json",
                             "propeller_render.png", "orthographic_views.png", "propeller_inspection.png",
                             "optimised_blade_sections.csv", "engineering_screen.json", "aircraft_mount.json"):
                (output/artifact).unlink(missing_ok=True)
            (ROOT/"web/archive.html").unlink(missing_ok=True)
        for artifact in folder.iterdir():
            publish(artifact, output/artifact.name)
    print(json.dumps(design, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--diameter", type=float, default=345)
    parser.add_argument("--rpm", type=float, default=6000)
    parser.add_argument("--speed", type=float, default=10)
    parser.add_argument("--thrust", type=float, default=5)
    run(parser.parse_args())
