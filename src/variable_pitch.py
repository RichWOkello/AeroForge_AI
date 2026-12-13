"""Kinematic rack-and-sector variable-pitch concept from the archived blade CAD."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import trimesh

PITCH_RADIUS_MM = 11.0
TOOTH_COUNT = 20
PRESSURE_ANGLE = np.deg2rad(20.)
REFERENCE_PITCH_DEG = 12.0  # Round-number display datum for the archived 75% blade station.


def pitch_state(stroke_mm):
    """Rack displacement equals the arc length rolled by each gear sector."""
    if not -4 <= stroke_mm <= 4:
        raise ValueError("Use the demonstration stroke of −4 to +4 mm.")
    angle = stroke_mm / PITCH_RADIUS_MM
    return {"stroke_mm": stroke_mm, "blade_delta_deg": float(np.rad2deg(angle)),
            "station_pitch_deg": REFERENCE_PITCH_DEG + float(np.rad2deg(angle))}


def sector_outline():
    """Generate a demonstrator spur sector with sampled involute flanks."""
    radius = PITCH_RADIUS_MM
    module = 2*radius/TOOTH_COUNT
    base = radius*np.cos(PRESSURE_ANGLE)
    root, tip = radius-1.25*module, radius+module
    tooth_angle = 2*np.pi/TOOTH_COUNT
    points = [(0.,0.)]

    def polar(r, angle):
        return (float(r*np.cos(angle)),float(r*np.sin(angle)))

    def involute(alpha):
        return np.tan(alpha)-alpha

    def half_angle(r):
        return tooth_angle/4 + involute(PRESSURE_ANGLE) - involute(np.arccos(base/r)) - .007

    for tooth in range(-4, 5):
        center = tooth*tooth_angle
        flank = np.linspace(base, tip, 8)
        points.append(polar(root, center-half_angle(base)))
        points.extend(polar(r, center-half_angle(r)) for r in flank)
        points.extend(polar(tip, position) for position in np.linspace(
            center-half_angle(tip),center+half_angle(tip),5)[1:-1])
        points.extend(polar(r, center+half_angle(r)) for r in flank[::-1])
        points.append(polar(root, center+half_angle(base)))
    return points


def build_parts(source, output):
    """Create editable component STEP files and visualization meshes in a neutral pose."""
    import cadquery as cq

    source, output = Path(source), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    original = cq.importers.importStep(str(source/"propeller.step")).val()
    design = json.loads((source/"optimised_propeller.json").read_bytes())
    cut_x = 25.875
    clip = cq.Solid.makeBox(200, 160, 160, cq.Vector(cut_x, -80, -80))
    blade = original.intersect(clip)

    def cylinder(radius, length, start, direction=(0, 0, 1)):
        return cq.Solid.makeCylinder(radius, length, cq.Vector(*start), cq.Vector(*direction))

    def annulus(outer, inner, length, start, direction=(0, 0, 1)):
        return cylinder(outer, length, start, direction).cut(cylinder(inner, length, start, direction))

    def box(dx, dy, dz, x, y, z):
        return cq.Solid.makeBox(dx, dy, dz, cq.Vector(x,y,z))

    x_axis = (1, 0, 0)
    spindle = cylinder(6.4, cut_x-7, (7,0,0), x_axis)
    spindle = spindle.fuse(cylinder(7.5, 2, (cut_x-1,0,0), x_axis))
    root = blade.fuse(spindle)
    sector = cq.Workplane("YZ",origin=(9,0,0)).polyline(sector_outline()).close().extrude(5).val()
    sector = sector.fuse(cylinder(7.6,5,(9,0,0),x_axis)).cut(cylinder(6.4,5,(9,0,0),x_axis))
    barrel = annulus(26, 23.5, 16, (0,0,-8)).cut(cylinder(8.2, 60, (-30,0,0), x_axis))
    rack_p = np.pi*(2*PITCH_RADIUS_MM/TOOTH_COUNT)
    face_y = PITCH_RADIUS_MM
    tooth_height = 1.0
    root_y = face_y+1.25
    tip_width = float(rack_p/4-tooth_height*np.tan(PRESSURE_ANGLE)-.09)
    root_width = float(rack_p/4+1.25*np.tan(PRESSURE_ANGLE)-.09)
    rack = box(5,2.4,16,9,root_y,-8)
    for tooth in range(-2,2):
        z = (tooth+.5)*rack_p
        shape = [(root_y,z-root_width),(face_y-tooth_height,z-tip_width),
                 (face_y-tooth_height,z+tip_width),(root_y,z+root_width)]
        rack = rack.fuse(cq.Workplane("YZ",origin=(9,0,0)).polyline(shape).close().extrude(5).val())
    left_rack = rack.rotate((0,0,0),(0,0,1),180)
    crosshead = cylinder(4.0, 8, (0,0,9)).fuse(
        box(27,4,2, -13.5,-2,8.8),
        box(4,15.5,2,-13.5,-13.5,8.8), 
        box(4,15.5,2,9.5,-2,8.8),
        box(4,3,2.1,9.5,12.25,7.5),
        box(4,3,2.1,-13.5,-15.25,7.5),
    )
    piston = cylinder(12, 4, (0,0,25)).fuse(cylinder(4, 9, (0,0,17)))
    dome = annulus(25.4,23.6,10,(0,0,7.5)).fuse(
        cq.Solid.makeCone(25.4, 13., 27, cq.Vector(0,0,15.5)),
    ).cut(cylinder(12.35, 22.5, (0,0,18)), cylinder(4.4, 6, (0,0,14)))
    spinner_outer = cq.Solid.makeCone(32, 2, 80, cq.Vector(0,0,6))
    spinner_inner = cq.Solid.makeCone(30, .7, 78, cq.Vector(0,0,6))
    spinner = spinner_outer.cut(spinner_inner)
    if dome.intersect(spinner).Volume() > 1e-3:
        raise RuntimeError("Dome shell intersects the spinner.")
    for stroke in (-4., 0., 4.):
        if dome.intersect(piston.translate((0, 0, stroke))).Volume() > 1e-3:
            raise RuntimeError(f"The demo piston intersects the dome at stroke {stroke} mm.")
    for stroke in range(-4,5):
        displacement = (0,0,stroke)
        angle = pitch_state(stroke)["blade_delta_deg"]
        gear_position = sector.rotate((0,0,0),x_axis,angle)
        if gear_position.intersect(rack.translate(displacement)).Volume() > 1e-3:
            raise RuntimeError(f"Rack and gear sector intersect at {stroke} mm.")
        for body in (crosshead, rack, left_rack):
            if dome.intersect(body.translate(displacement)).Volume() > 1e-3:
                raise RuntimeError(f"Moving actuator intersects the dome at {stroke} mm.")
    drive = cylinder(7, 16, (0,0,-23)).fuse(cylinder(25, 3, (0,0,-10)))
    bearing = annulus(8, 6.6, 7, (19,0,0), x_axis)
    parts = [
        ("adapter", "Aircraft adapter", annulus(34, 10, 5, (0,0,-47)), "#607083", "fixed"),
        ("housing", "Drive housing", annulus(21, 8, 29, (0,0,-42)), "#97a6b3", "fixed"),
        ("shaft", "Drive shaft and web", drive, "#d4a146", "hub"),
        ("barrel", "Hub barrel", barrel, "#b67e49", "hub"),
        ("right_bearing", "Right pitch bearing", bearing, "#d8dce2", "hub"),
        ("left_bearing", "Left pitch bearing", bearing.rotate((0,0,0),(0,0,1),180), "#d8dce2", "hub"),
        ("right_blade", "Right blade and trunnion", root, "#315775", "right_blade"),
        ("left_blade", "Left blade and trunnion", root.rotate((0,0,0),(0,0,1),180), "#315775", "left_blade"),
        ("right_gear", "Right blade gear sector", sector, "#e5aa3e", "right_blade"),
        ("left_gear", "Left blade gear sector", sector.rotate((0,0,0),(0,0,1),180), "#e5aa3e", "left_blade"),
        ("right_rack", "Right axial gear rack", rack, "#f07743", "actuator"),
        ("left_rack", "Left axial gear rack", left_rack, "#f07743", "actuator"),
        ("crosshead", "Axial crosshead and rod", crosshead, "#c86e32", "actuator"),
        ("piston", "Piston", piston, "#e0a440", "actuator"),
        ("dome", "Dome shell (piston cylinder)", dome, "#327a85", "hub"),
        ("spinner", "Spinner shell", spinner, "#cad7e4", "hub"),
    ]
    manifest = {"source_design_id": design["design_id"], "diameter_mm": design["diameter_mm"],
                "gear_pitch_radius_mm": PITCH_RADIUS_MM,
                "rack_sector_and_dome_actuator_screen_mm": list(range(-4,5)),
                "piston_dome_interference_screen_mm": [-4, 0, 4], "parts": []}
    for key, label, solid, color, role in parts:
        if not solid.isValid():
            raise RuntimeError(f"Invalid variable-pitch component {key}")
        cq.exporters.export(solid, str(output/f"{key}.step"))
        cq.exporters.export(solid, str(output/f"{key}.stl"), tolerance=.12, angularTolerance=.2)
        manifest["parts"].append(dict(key=key, name=label, color=color, role=role))
    (output/"manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def load_parts(directory):
    directory = Path(directory)
    manifest = json.loads((directory/"manifest.json").read_text(encoding="utf-8"))
    return [(part, trimesh.load_mesh(directory/f"{part['key']}.stl")) for part in manifest["parts"]]


def governor_trace():
    """Illustrative RPM feedback with an assumed load, rate lag and stroke limits."""
    target_rpm = 6000.
    target_speed = target_rpm*np.pi/30
    inertia, torque, dt = .001, .40, .01
    speed, integral, stroke = target_speed, 0., 0.
    result = []
    for time in np.arange(0, 6+dt/2, dt):
        rpm = speed*30/np.pi
        pitch = pitch_state(stroke)["blade_delta_deg"]
        error = rpm-target_rpm
        command = .003*error+integral
        if abs(command) < 4 or error*command < 0:
            integral += .006*error*dt
        load = torque*(speed/target_speed)**2*(1+.037*pitch)
        drive = torque*(1.14 if time >= 1.5 else 1.)
        result.append((time, rpm, target_rpm, stroke, pitch))
        speed += (drive-load)*dt/inertia
        stroke += (np.clip(command,-4,4)-stroke)*dt/.18
    return pd.DataFrame(result, columns=["Time (s)", "RPM", "Target RPM", "Stroke (mm)", "Pitch change (deg)"])


def pitch_figure(parts, stroke=0, rotor_deg=0, view="Cutaway", labels=True):
    fig = go.Figure()
    angle = np.deg2rad(pitch_state(stroke)["blade_delta_deg"])
    spin = trimesh.transformations.rotation_matrix(np.deg2rad(rotor_deg), [0,0,1])
    for part, base in parts:
        key, role = part["key"], part["role"]
        if view == "Dome exposed" and key == "spinner":
            continue
        if view == "Gears exposed" and key in ("spinner","dome","barrel","housing"):
            continue
        mesh = base.copy()
        if role == "actuator":
            mesh.apply_translation([0,0,stroke])
        if role in ("right_blade","left_blade"):
            direction = 1 if role == "right_blade" else -1
            mesh.apply_transform(trimesh.transformations.rotation_matrix(direction*angle, [1,0,0]))
        if role != "fixed":
            mesh.apply_transform(spin)
        vertices, faces = mesh.vertices, mesh.faces
        if view == "Cutaway" and key in ("spinner", "barrel", "dome"):
            vertices, faces, _ = trimesh.intersections.slice_faces_plane(
                vertices, faces, np.array([0,1,0]), np.zeros(3))
        x,y,z = vertices.T
        i,j,k = faces.T
        opacity = .30 if view == "Cutaway" and key in ("barrel","housing","spinner","dome") else 1
        fig.add_trace(go.Mesh3d(x=x,y=y,z=z,i=i,j=j,k=k, color=part["color"], opacity=opacity,
                                name=part["name"], showlegend=True, hoverinfo="name",
                                lighting=dict(ambient=.65,diffuse=.8,specular=.32,roughness=.44)))
    extent = {"Gears exposed": 30, "Cutaway": 85, "Dome exposed": 76}.get(view,210)
    axis = dict(visible=False,range=[-extent,extent])
    annotations = []
    if labels and view in ("Cutaway", "Gears exposed"):
        callouts = [
            ("Spinner shell", (12, 0, 48), 110, -32, True),
            ("Tapered dome shell", (17, 0, 30), 95, -35, True),
            ("Piston", (0, -7, 27+stroke), -95, -38, True),
            ("Right blade gear sector", (11, 8, 7), 140, -22, True),
            ("Left blade gear sector", (-11, -9, 3), -140, -20, True),
            ("Axial gear rack", (-11, -14, stroke), -95, 65, True),
            ("Blade pitch bearing", (22, -3, 2), 110, 27, True),
            ("Drive housing", (0, -13, -28), 93, 23, False),
            ("Aircraft adapter", (0, -21, -44), -108, 22, False),
        ]
        if view == "Gears exposed":
            callouts = [item for item in callouts if item[0] in (
                "Right blade gear sector","Left blade gear sector","Axial gear rack")]
        for name, point, dx, dy, moving in callouts:
            x,y,z = (spin @ [*point, 1])[:3] if moving else point
            annotations.append(dict(x=x,y=y,z=z,text=name,ax=dx,ay=dy,
                                    arrowcolor="#335b79",arrowwidth=1.1,arrowsize=.7,
                                    bgcolor="#f5f9ff",font=dict(color="#18364f",size=12)))
    fig.update_layout(height=610, margin=dict(t=5,b=0,l=0,r=0), uirevision=f"pitch-{view}",
                      legend=dict(orientation="h",y=0), scene=dict(aspectmode="cube",
                      xaxis=axis,yaxis=axis,zaxis=axis,dragmode="orbit",
                      annotations=annotations,
                      camera=dict(eye=dict(x=.95 if view=="Gears exposed" else .62,y=-.88,z=.71),
                                  up=dict(x=0,y=0,z=1))))
    return fig


if __name__ == "__main__":
    outputs = Path(__file__).resolve().parents[1]/"outputs"
    build_parts(outputs/"archive/aerodynamic_review", outputs/"variable_pitch")
