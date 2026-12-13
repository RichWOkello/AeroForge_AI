from pathlib import Path
import json, sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
import trimesh
import pandas as pd
ROOT=Path(__file__).resolve().parent; out=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'outputs'; design=json.loads((out/'optimised_propeller.json').read_text()); mesh=trimesh.load(out/'propeller.stl',force='mesh')
# Orthographic studio render of the actual exported CAD mesh. No generated artwork.
def draw(ax,elev,azim):
    e,a=np.deg2rad([elev,azim]); view=np.array([np.cos(e)*np.cos(a),np.cos(e)*np.sin(a),np.sin(e)]); right=np.array([-np.sin(a),np.cos(a),0]); up=np.cross(view,right); xyz=mesh.triangles; proj=xyz@np.array([right,up]).T; depth=xyz.mean(1)@view; order=np.argsort(depth); n=mesh.face_normals; light=np.array([-.25,-.45,.86]); light/=np.linalg.norm(light); lit=np.clip(n@light,0,1); spec=np.clip(n@(light+view)/np.linalg.norm(light+view),0,1)**18; c=np.clip(np.array([.29,.39,.48])[None,:]+lit[:,None]*np.array([.45,.43,.40])+spec[:,None]*.35,0,1); ax.add_collection(PolyCollection(proj[order],facecolors=c[order],edgecolors='none',antialiased=True)); ax.autoscale_view(); ax.set_aspect('equal'); ax.axis('off'); ax.margins(.08)
subtitle = ("Trial hub and root transition / archived blade stations"
            if "parent_design_id" in design else "Data-selected blade geometry / conceptual solid CAD")
fig=plt.figure(figsize=(13,7),facecolor='#f3f7fa'); ax=fig.add_axes([.06,.23,.88,.60]); draw(ax,58,-68); fig.text(.065,.91,'AEROFORGE DESIGN STUDY',fontsize=24,fontweight='bold',color='#142c40'); fig.text(.066,.86,subtitle,fontsize=12,color='#516b7e'); fig.text(.07,.12,f"Ø {design['diameter_mm']:.1f} mm     /     2 blades     /     ID {design['design_id']}",fontsize=14,color='#183c52'); fig.text(.07,.075,'Actual STEP-derived mesh render • assumed section and hub • not cleared for rotation',fontsize=10,color='#516b7e'); fig.savefig(out/'propeller_render.png',dpi=160,facecolor=fig.get_facecolor()); plt.close(fig)
fig,axs=plt.subplots(2,2,figsize=(12,7),facecolor='white');
for ax,(e,a,t) in zip(axs.flat,[(90,-90,'Top'),(0,-90,'Side'),(20,10,'Axial'),(55,-65,'Isometric')]): draw(ax,e,a); ax.set_title(t,loc='left',color='#142c40')
fig.suptitle('AeroForge • actual CAD orthographic study',fontweight='bold'); fig.savefig(out/'orthographic_views.png',dpi=150); plt.close(fig)

# Close-ups and true-scale section plots from the same exported design.
payload = json.loads((out/"section_points.json").read_text(encoding="utf-8"))
stations = pd.read_csv(out/"optimised_blade_sections.csv")
radius = design["diameter_mm"]/2
fig, panels = plt.subplots(2, 2, figsize=(13, 8), layout="constrained", facecolor="#f7faff")
hub, tip, inner, outer = panels.flat
for axis, title in [(hub, "Hub and shaft bore"), (tip, "Outer blade and tip")]:
    draw(axis, 66, -90)
    axis.set_title(title, loc="left", color="#142c40", fontweight="bold")
hub.set_xlim(-.32*radius, .32*radius)
hub.set_ylim(-.25*radius, .25*radius)
tip.set_xlim(.62*radius, 1.04*radius)
tip.set_ylim(-.15*radius, .15*radius)
for axis, fraction in [(inner, .35), (outer, .75)]:
    index = (stations.r_over_R - fraction).abs().idxmin()
    row = stations.loc[index]
    loop = np.array(payload["profiles"][index])
    chord = row.chord_over_R*radius
    tangential, axial = np.vstack((loop, loop[:1]))[:, 1:].T
    axis.fill(tangential, axial, color="#d5eaf6")
    axis.plot(tangential, axial, color="#176295", lw=2)
    axis.set(title=f"{row.r_over_R:.0%} radius · chord {chord:.2f} mm · twist {row.twist_deg:.2f}°",
             xlabel="Tangential position (mm)", ylabel="Axial position (mm)", aspect="equal")
    axis.grid(alpha=.24)
fig.suptitle(f"Propeller inspection  /  {design['design_id']}", x=.06, ha="left",
             fontsize=21, fontweight="bold", color="#142c40")
fig.savefig(out/"propeller_inspection.png", dpi=190)
plt.close(fig)
