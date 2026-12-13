"""Dataset-aware and numerical regression tests for the archival workflow."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import main
from src.archive_data import inventory_volumes, load_thin_electric, tunnel_rows
from src.assistant import ask
from src.core import ROOT
from src.engineering import Motor, aerodynamic_screen, simulate_motor, structural_screen
from src.grouped import search
from src.mount import mount_spec, shaft_motion
from src.variable_pitch import PITCH_RADIUS_MM, governor_trace, load_parts, pitch_figure, pitch_state
from review_aerodynamics import measured_at


def test_full_build_uses_archive_when_preview_is_absent(tmp_path, monkeypatch):
    volume = tmp_path/"data/raw/uiuc/volume-1/data"
    volume.mkdir(parents=True)
    monkeypatch.setattr(main, "ROOT", tmp_path)

    class ArchiveReached(Exception):
        pass

    def check_source(folder):
        assert folder == volume
        raise ArchiveReached()

    monkeypatch.setattr(main, "load_data", check_source)
    with pytest.raises(ArchiveReached):
        main.run(SimpleNamespace(full=True))
    with pytest.raises(ValueError, match="python main.py --full"):
        main.run(SimpleNamespace(full=False))


def test_uiuc_run_metadata_and_line_provenance(tmp_path):
    path = tmp_path/"apce_13x65_2011od_3030.txt"
    path.write_text("RPM average =  3030\nJ CT CP eta\n0.137985 0.086643 0.033634 0.355454\n")
    rows, line = tunnel_rows(path, 3030)
    assert line == 3
    assert rows[0, 1] == pytest.approx(.086643)
    with pytest.raises(ValueError, match="RPM mismatch"):
        tunnel_rows(path, 3031)


def test_official_archive_provenance_when_available():
    raw = ROOT/"data/raw"
    if not (raw/"uiuc_archive.json").exists() or not (raw/"apc_archive.json").exists():
        pytest.skip("Official local archives are optional for CI")
    frame, geometry, audit = load_thin_electric(raw)
    assert set(inventory_volumes(raw)) == {f"volume-{i}" for i in range(1, 5)}
    assert audit["matches"] == len(geometry) == 17
    assert frame.source.nunique() == audit["runs"] == 128
    assert frame.blades.eq(2).all()
    assert frame.diameter_basis.str.contains("unverified").all()
    assert frame.geometry_source.str.endswith("-PERF.PE0").all()
    assert frame.source_url.str.contains("/volume-4/data/", regex=False).all()
    assert frame.loc[frame.source.str.contains("2011od"), "source_line"].min() == 3
    assert geometry["13x10"][0] == pytest.approx(6.475*50.8)


def test_archival_candidate_exports_when_present():
    directory = ROOT/"outputs/archive"
    if not (directory/"cad_verification.json").exists():
        pytest.skip("Archive CAD has not been generated")
    design = json.loads((directory/"optimised_propeller.json").read_text())
    report = json.loads((directory/"cad_verification.json").read_text())
    section_file = directory/"section_points.json"
    payload = json.loads(section_file.read_bytes())
    assert report["section_payload_sha256"] == hashlib.sha256(section_file.read_bytes()).hexdigest()
    assert report["design_id"] == design["design_id"] == payload["design_id"]
    assert design["acceptance"] == "unsupported" and not design["thrust_screen_pass"]
    assert abs(report["bounding_box_mm"][0] - design["diameter_mm"]) < 1
    assert report["mesh_watertight"]
    assert design["design_id"] in (ROOT/"web/archive.html").read_text(encoding="utf-8")


def test_unsupported_domain_cannot_produce_geometry():
    result, sections, candidates = search(pd.DataFrame({"propeller": []}), {}, None, {}, diameter_mm=1000)
    assert result["acceptance"] == "unsupported"
    assert sections is None and candidates.empty


def test_engineering_screens_and_motor_limits():
    directory = ROOT/"outputs"
    design = json.loads((directory/"optimised_propeller.json").read_text())
    profiles = json.loads((directory/"section_points.json").read_text())["profiles"]
    sections = pd.read_csv(directory/"optimised_blade_sections.csv")
    aero, span = aerodynamic_screen(design, sections)
    assert aero["converged"] and aero["thrust_N"] > 0
    loads = structural_screen(design, profiles, span, density=1700)
    assert loads["centrifugal_force_N"] > 0
    assert loads["nominal_combined_stress_MPa"] > 0
    motor = Motor()
    response = simulate_motor(motor, 6000, (.085, .18, .0004), design["torque_Nm"], design["rpm"])
    assert response["Voltage (V)"].between(0, motor.supply_V).all()
    assert response["Current (A)"].between(0, motor.current_limit_A).all()
    assert response["Speed (RPM)"].iloc[-1] > 0


def test_assistant_uses_authoritative_thrust_values():
    design = {
        "design_id": "example", "target_thrust_N": 5, "thrust_N": 12.45,
        "power_W": 193.59, "reason": "Acceptance unsupported.",
    }
    answer = ask("Ollama (local)", "What is the predicted thrust?", design, {}, [])
    assert "targets 5 N" in answer and "predicts 12.45 N" in answer


def test_concept_mount_matches_hub_and_simulates_shaft_phase():
    directory = ROOT/"outputs"
    design = json.loads((directory/"optimised_propeller.json").read_text())
    mount = mount_spec(design)
    assert mount["shaft_diameter_mm"] + mount["clearance_mm"] == pytest.approx(2*design["bore_radius_mm"])
    flange, retainer = mount["parts"][-2:]
    assert retainer["bottom"]-flange["top"] == pytest.approx(design["hub_height_mm"])
    motion = shaft_motion(design, 6000)
    assert motion["Rotor turns"].is_monotonic_increasing
    assert motion["Angle (deg)"].between(0, 360, inclusive="left").all()


def test_parent_run_comparison_requires_joint_support():
    records = pd.DataFrame({
        "source": ["lower", "lower", "upper", "upper"], "rpm": [5900, 5900, 6100, 6100],
        "J": [.2, .4, .2, .4], "CT": [.08, .04, .10, .06], "CP": [.03, .02, .04, .03],
    })
    values, runs = measured_at(records, 6000, .3)
    assert values == pytest.approx([.07, .03])
    assert runs == ["lower", "upper"]
    with pytest.raises(ValueError, match="bracketing"):
        measured_at(records, 6000, .5)


def test_variable_pitch_linkage_and_governor():
    for stroke in (-4, 0, 3, 4):
        pose = pitch_state(stroke)
        assert PITCH_RADIUS_MM * np.deg2rad(pose["blade_delta_deg"]) == pytest.approx(stroke)
    with pytest.raises(ValueError, match="demonstration stroke"):
        pitch_state(4.5)
    trace = governor_trace()
    assert trace["Stroke (mm)"].between(-4, 4).all()
    assert abs(trace.RPM.iloc[-1]-6000) < (trace.RPM-6000).abs().max()
    directory = ROOT/"outputs/variable_pitch"
    if (directory/"manifest.json").exists():
        parts = load_parts(directory)
        closed = pitch_figure(parts, view="Spinner fitted")
        cutaway = pitch_figure(parts, stroke=3)
        assert any(annotation.text=="Tapered dome shell" for annotation in cutaway.layout.scene.annotations)
        assert any(trace.name=="Dome shell (piston cylinder)" for trace in cutaway.data)
        gears = pitch_figure(parts, view="Gears exposed")
        assert {trace.name for trace in gears.data} >= {"Right blade gear sector", "Left blade gear sector",
                                                     "Right axial gear rack", "Left axial gear rack"}
        assert len(cutaway.data[-1].i) < len(closed.data[-1].i)
