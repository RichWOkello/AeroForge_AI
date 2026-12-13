"""Standalone, offline viewer for the same triangle mesh delivered by the CAD pipeline."""
from html import escape
from pathlib import Path
import json
import sys

import plotly.graph_objects as go
import trimesh

ROOT = Path(__file__).resolve().parent
VIEWER_CONFIG = {"displaylogo": False, "scrollZoom": True}


def mesh_figure(mesh_file, axes=False, manufacturing=False):
    mesh = trimesh.load(mesh_file, force="mesh")
    x, y, z = mesh.vertices.T
    i, j, k = mesh.faces.T
    center = mesh.bounds.mean(axis=0)
    span = float(mesh.extents[0])
    half_extent = float(mesh.extents.max()) * .66

    def ranges(focus_x, extent):
        return [[float(mid)-extent, float(mid)+extent] for mid in [center[0]+focus_x, *center[1:]]]

    def camera(x, y, z):
        return dict(eye=dict(x=x, y=y, z=z), center=dict(x=0, y=0, z=0),
                    up=dict(x=0, y=0, z=1), projection=dict(type="perspective"))

    full_view = camera(.19, -.69, .63)
    axis_settings = [
        dict(title="mm", visible=axes, range=limits) for limits in ranges(0, half_extent)
    ]
    fig = go.Figure(go.Mesh3d(
        x=x, y=y, z=z, i=i, j=j, k=k, color="#7da8c3",
        lighting=dict(ambient=.59, diffuse=.84, specular=.48, roughness=.38),
        lightposition=dict(x=100, y=-200, z=300), flatshading=False, hoverinfo="skip",
    ))
    fig.update_layout(
        paper_bgcolor="#f7faff", height=560, margin=dict(l=0,r=0,t=48,b=0),
        scene=dict(aspectmode="cube", dragmode="orbit",
                   xaxis=axis_settings[0], yaxis=axis_settings[1], zaxis=axis_settings[2],
                   camera=full_view),
    )
    if manufacturing:
        box = trimesh.creation.box(mesh.extents+6)
        box.apply_translation(mesh.bounds.mean(axis=0))
        a,b,c = box.vertices.T
        ni,nj,nk = box.faces.T
        stock = go.Mesh3d(x=a,y=b,z=c,i=ni,j=nj,k=nk,color="#8ec5e2",opacity=.19,hoverinfo="skip")
        fig.add_trace(stock)
        fig.frames = [
            go.Frame(name="Stock envelope", layout=dict(scene_camera=full_view), data=[go.Mesh3d(visible=True)], traces=[1]),
            go.Frame(name="Upper setup review", layout=dict(scene_camera_eye=dict(x=0,y=-.16,z=.86)), data=[go.Mesh3d(visible=False)], traces=[1]),
            go.Frame(name="Lower setup review", layout=dict(scene_camera_eye=dict(x=0,y=-.16,z=-.86)), data=[go.Mesh3d(visible=False)], traces=[1]),
        ]
        fig.update_layout(updatemenus=[dict(type="buttons", buttons=[
            dict(label=f.name, method="animate", args=[[f.name], {"mode":"immediate","frame":{"duration":450,"redraw":True}}])
            for f in fig.frames
        ])])
    else:
        presets = [
            ("Full propeller", 0, half_extent, full_view),
            ("Plan view", 0, half_extent, camera(0, -.02, .98)),
            ("Hub and bore", 0, span*.15, camera(.18, -.86, 1.05)),
            ("Blade root", span*.14, span*.17, camera(.14, -.87, 1.10)),
            ("Blade tip", span*.42, span*.17, camera(.15, -.87, 1.08)),
        ]
        buttons = []
        for label, focus, extent, view in presets:
            update = {f"scene.{axis}axis.range": limits for axis, limits in zip("xyz", ranges(focus, extent))}
            update["scene.camera"] = view
            buttons.append(dict(label=label, method="relayout", args=[update]))
        fig.update_layout(updatemenus=[dict(type="dropdown", direction="down", buttons=buttons,
                                            x=.015, y=1.09, xanchor="left", yanchor="top")])
    return fig


def viewer(out, destination):
    design = json.loads((out/"optimised_propeller.json").read_text(encoding="utf-8"))
    fig = mesh_figure(out/"propeller.stl")
    graph = fig.to_html(full_html=False, include_plotlyjs=True, config=VIEWER_CONFIG)
    name = escape(design["design_id"])
    source = escape(design["source_scope"])
    screening = "Request unsupported" if not design["thrust_screen_pass"] else "Thrust screen passed"
    if design.get("diameter_fallback"):
        screening += " · diameter fallback"
    destination.write_text(f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AeroForge · {name}</title>
<style>
body{{font:16px system-ui;background:radial-gradient(ellipse at 5% 1%,#dbeafa,white 67%);color:#142a42;margin:0}}
main{{max-width:1140px;margin:auto;padding:32px}}h1{{font-size:clamp(36px,7vw,64px);letter-spacing:-.055em;margin:8px 0}}
.cards{{display:flex;gap:12px;flex-wrap:wrap}} article{{background:#ffffffc7;border:1px solid #dbe7f3;border-radius:18px;padding:17px;flex:1;min-width:135px}}
strong{{display:block;font-size:24px}} .viewer{{border:1px solid #dae5f0;border-radius:24px;overflow:hidden;margin-top:18px}}
a{{color:#12578a}} p{{color:#355571}}
</style><main><small>AEROFORGE AI / {name}</small><h1>Propeller geometry</h1><p>{source} · {screening}</p>
<div class="cards"><article>Diameter<strong>{design['diameter_mm']:.1f} mm</strong></article>
<article>Predicted thrust<strong>{design['thrust_N']:.2f} N</strong></article>
<article>Predicted shaft power<strong>{design['power_W']:.1f} W</strong></article>
<article>Predicted efficiency<strong>{design['efficiency']:.1%}</strong></article></div>
<div class="viewer">{graph}</div><p>Use the view menu for the hub, blade root or tip. Drag to orbit and scroll to zoom.</p>
</main></html>""", encoding="utf-8")


if __name__ == "__main__":
    viewer(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/"outputs",
           Path(sys.argv[2]) if len(sys.argv)>2 else ROOT/"web/index.html")
