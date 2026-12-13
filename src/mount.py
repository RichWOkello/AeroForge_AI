"""Conceptual motor-to-airframe mount and ideal rotor motion."""
import numpy as np
import plotly.graph_objects as go
import trimesh
from scipy.integrate import cumulative_trapezoid

from src.engineering import Motor, simulate_motor


def mount_spec(design):
    """Use the actual hub envelope and an illustrative aircraft-side interface."""
    bore = 2 * design["bore_radius_mm"]
    shaft = bore - .20
    half_hub = design["hub_height_mm"] / 2
    face = -half_hub
    parts = [
        dict(name="Airframe adapter plate", outer=36., inner=8., bottom=face-42, top=face-37, fixed=True),
        dict(name="Motor housing", outer=25., inner=shaft/2+.6, bottom=face-37, top=face-5, fixed=True),
        dict(name="Drive shaft", outer=shaft/2, inner=0., bottom=face-32, top=half_hub+5, fixed=False),
        dict(name="Drive flange", outer=13., inner=shaft/2, bottom=face-4, top=face, fixed=False),
        dict(name="Front retainer", outer=11., inner=shaft/2, bottom=half_hub, top=half_hub+5, fixed=False),
    ]
    return {
        "design_id": design["design_id"], "bore_diameter_mm": bore, "shaft_diameter_mm": shaft,
        "clearance_mm": bore-shaft, "bolt_circle_diameter_mm": 60.,
        "bolt_hole_diameter_mm": 4.5, "parts": parts,
        "assumptions": "Illustrative adapter, housing, drive flange and retainer. Aircraft structure, fasteners, thread and bearing details require engineering inputs.",
    }


def shaft_motion(design, requested_rpm):
    motion = simulate_motor(Motor(), requested_rpm, (.085, .18, .0004),
                            design["torque_Nm"], design["rpm"])
    motion["Rotor turns"] = cumulative_trapezoid(motion["Speed (RPM)"]/60, motion["Time (s)"], initial=0)
    motion["Angle (deg)"] = (motion["Rotor turns"]*360) % 360
    return motion


def assembly_figure(mesh_file, spec, angle_deg=0, separation_mm=0, close_up=True):
    """Display the selected propeller on a fixed adapter and a coaxial rotor."""
    blades = trimesh.load(mesh_file, force="mesh")
    blades.apply_transform(trimesh.transformations.rotation_matrix(np.deg2rad(angle_deg), [0, 0, 1]))
    blades.apply_translation([0, 0, separation_mm])
    fig = go.Figure()

    def add(mesh, name, color):
        x, y, z = mesh.vertices.T
        i, j, k = mesh.faces.T
        fig.add_trace(go.Mesh3d(x=x, y=y, z=z, i=i, j=j, k=k, name=name, color=color,
                                showlegend=True, hoverinfo="name",
                                lighting=dict(ambient=.63, diffuse=.83, specular=.30, roughness=.5)))

    colors = ["#455a70", "#5e778d", "#a9bccb", "#d78a31", "#f2ad53"]
    for index, (part, color) in enumerate(zip(spec["parts"], colors)):
        bottom, top = part["bottom"], part["top"]
        height = top-bottom
        gap = (separation_mm*2 if index == 4 else 0)
        if index == 0:
            import cadquery as cq
            bolt_radius = spec["bolt_circle_diameter_mm"]/2
            plate = cq.Workplane("XY").circle(part["outer"]).circle(part["inner"]).extrude(height)
            centers = [(bolt_radius, 0), (0, bolt_radius), (-bolt_radius, 0), (0, -bolt_radius)]
            plate = plate.faces(">Z").workplane().pushPoints(centers).hole(spec["bolt_hole_diameter_mm"])
            vertices, faces = plate.val().tessellate(.10)
            shape = trimesh.Trimesh(vertices=[point.toTuple() for point in vertices], faces=faces)
            shape.apply_translation([0, 0, bottom])
        else:
            shape = (trimesh.creation.annulus(part["inner"], part["outer"], height=height, sections=64)
                     if part["inner"] else trimesh.creation.cylinder(part["outer"], height=height, sections=64))
            shape.apply_translation([0, 0, (bottom+top)/2+gap])
        add(shape, part["name"], color)
    add(blades, "Propeller", "#7ab1d4")
    span = float(blades.extents.max())
    extent = max(43, separation_mm+30) if close_up else span*.63
    zmid = -13 + separation_mm/2
    fig.update_layout(
        height=530, margin=dict(l=0,r=0,t=8,b=0),
        legend=dict(orientation="h", yanchor="bottom", y=.02),
        scene=dict(
            aspectmode="cube", dragmode="orbit",
            xaxis=dict(visible=False, range=[-extent, extent]),
            yaxis=dict(visible=False, range=[-extent, extent]),
            zaxis=dict(visible=False, range=[zmid-extent, zmid+extent]),
            camera=dict(eye=dict(x=.62,y=-.76,z=.56), up=dict(x=0,y=0,z=1)),
        ),
    )
    return fig
