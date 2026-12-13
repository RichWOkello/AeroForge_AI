"""Construct and verify conceptual propeller solids from traceable station geometry."""
import hashlib
import json
from pathlib import Path

import cadquery as cq
import numpy as np
import trimesh
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib


def section_points(radius, chord, twist, n=45):
    """Legacy preview's closed-trailing-edge NACA 4412 analytic section."""
    x = (1-np.cos(np.linspace(0, np.pi, n)))/2
    m, p, t = .04, .4, .12
    yc = np.where(x < p, m/p**2*(2*p*x-x*x), m/(1-p)**2*((1-2*p)+2*p*x-x*x))
    slope = np.where(x < p, 2*m/p**2*(p-x), 2*m/(1-p)**2*(p-x))
    theta = np.arctan(slope)
    yt = 5*t*(.2969*np.sqrt(x)-.126*x-.3516*x*x+.2843*x**3-.1036*x**4)
    upper = np.c_[x-yt*np.sin(theta), yc+yt*np.cos(theta)]
    lower = np.c_[x+yt*np.sin(theta), yc-yt*np.cos(theta)]
    return place_section(radius, chord, twist, upper, lower)


def place_section(radius, chord, twist, upper, lower):
    xy = np.vstack([upper, lower[-2:0:-1]])
    xy[:, 0] -= .25
    xy *= chord
    angle = np.deg2rad(twist)
    c, s = np.cos(angle), np.sin(angle)
    yz = xy @ [[c, s], [-s, c]]
    return np.c_[np.full(len(yz), radius), yz]


def airfoil_coordinates(path):
    source = np.loadtxt(path, skiprows=1)
    nose = source[:, 0].argmin()
    x = (1-np.cos(np.linspace(0, np.pi, 45)))/2
    surfaces = [source[:nose+1][::-1], source[nose:]]
    upper, lower = [np.interp(x, side[:, 0], side[:, 1]) for side in surfaces]
    # A common closed trailing edge keeps the reference profiles compatible for lofting.
    upper[-1] = lower[-1] = (upper[-1] + lower[-1])/2
    if not np.isfinite([upper, lower]).all() or np.any(upper < lower):
        raise ValueError(f"Invalid reference airfoil {path}")
    return x, upper, lower


def solid_extents(solid):
    bounds = Bnd_Box()
    BRepBndLib.AddOptimal_s(solid.wrapped, bounds, False, False)
    lowest_x, lowest_y, lowest_z, highest_x, highest_y, highest_z = bounds.Get()
    return [highest_x-lowest_x, highest_y-lowest_y, highest_z-lowest_z]


def build(design, sections, out, airfoil_dir=None):
    out = Path(out)
    radius = design["diameter_mm"]/2
    hub, height, bore = [design[k] for k in ("hub_radius_mm", "hub_height_mm", "bore_radius_mm")]
    profiles = []
    wires = []
    source_hashes = {}
    use_reference = "thickness_ratio" in sections
    if use_reference:
        airfoil_dir = Path(airfoil_dir)
        paths = [airfoil_dir / f for f in ("e63.dat", "naca4412.dat")]
        x, e_upper, e_lower = airfoil_coordinates(paths[0])
        _, n_upper, n_lower = airfoil_coordinates(paths[1])
        source_hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    for row in sections.itertuples():
        r, chord = row.r_over_R*radius, row.chord_over_R*radius
        if use_reference:
            w = row.apc12_weight
            upper = (1-w)*e_upper + w*n_upper
            lower = (1-w)*e_lower + w*n_lower
            center = (upper+lower)/2
            thickness = (upper-lower)/2
            spread = thickness * row.thickness_ratio / (2*thickness.max())
            points = place_section(r, chord, row.twist_deg, np.c_[x, center+spread], np.c_[x, center-spread])
            middle = len(points)//2
            segments = (points[:middle+1], np.vstack((points[middle:],points[:1])))
            wires.append(cq.Wire.assembleEdges([
                cq.Edge.makeSpline([cq.Vector(*pt) for pt in segment]) for segment in segments
            ]))
        else:
            points = section_points(r, chord, row.twist_deg)
            wires.append(cq.Wire.makePolygon([cq.Vector(*pt) for pt in points], close=True))
        profiles.append(points.tolist())
    blade = cq.Solid.makeLoft(wires, ruled=not use_reference)
    other = blade.rotate((0, 0, 0), (0, 0, 1), 180)
    center = cq.Workplane("XY").circle(hub).extrude(height/2, both=True).val()
    hole = cq.Solid.makeCylinder(bore, height*3, cq.Vector(0, 0, -height*1.5))
    solid = center.fuse(blade, other).cut(hole)
    if not solid.isValid() or len(solid.Solids()) != 1:
        raise RuntimeError("CAD solid did not form a single valid body")
    cq.exporters.export(solid, str(out/"propeller.step"))
    cq.exporters.export(solid, str(out/"propeller.stl"), tolerance=.035, angularTolerance=.12)
    mesh = trimesh.load(out/"propeller.stl", force="mesh")
    if not mesh.is_watertight or not mesh.is_winding_consistent:
        raise RuntimeError("Exported mesh is not a closed, consistently wound surface.")
    mesh.export(out/"propeller.glb")
    payload = {
        "design_id": design["design_id"], "units": "mm", "profiles": profiles,
        "hub_radius_mm": hub, "hub_height_mm": height, "bore_radius_mm": bore,
        "airfoil_reference_sha256": source_hashes,
    }
    (out/"section_points.json").write_text(json.dumps(payload), encoding="utf-8")
    extents = solid_extents(solid)
    if not np.isclose(extents[0], design["diameter_mm"], rtol=0, atol=.1):
        raise RuntimeError("Solid span differs from the selected diameter.")
    return {
        "design_id": design["design_id"], "solid_valid": True, "solid_count": 1,
        "volume_mm3": solid.Volume(), "bounding_box_mm": extents,
        "mesh_bounding_box_mm": mesh.extents.tolist(),
        "mesh_watertight": True, "CAD_engine": "CadQuery/OpenCascade",
        "loft": "smooth section splines" if use_reference else "ruled preview",
        "section_payload_sha256": hashlib.sha256((out/"section_points.json").read_bytes()).hexdigest(),
    }
