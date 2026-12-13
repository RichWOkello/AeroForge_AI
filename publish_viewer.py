"""Build the self-contained public variable-pitch viewer from the released CAD meshes."""
from pathlib import Path
import json

from src.variable_pitch import PITCH_RADIUS_MM, load_parts, pitch_figure


ROOT = Path(__file__).resolve().parent


def build_public_viewer():
    parts = load_parts(ROOT/"outputs/variable_pitch")
    figure = pitch_figure(parts, view="Spinner fitted", labels=False)
    roles = []
    keys = []
    for trace, (part, _) in zip(figure.data, parts):
        trace.x, trace.y, trace.z = list(trace.x), list(trace.y), list(trace.z)
        roles.append(part["role"])
        keys.append(part["key"])
        trace.visible = part["key"] not in {"spinner","dome","barrel","housing"}
    for axis in "xyz":
        figure.layout.scene[axis+"axis"].range = [-34,34]
    plot = figure.to_html(
        full_html=False, include_plotlyjs=True, div_id="assembly", config={"displaylogo":False, "scrollZoom":True},
        post_script="""
const graph = document.getElementById('{plot_id}');
const source = graph.data.map(trace => ({y:Array.from(trace.y),z:Array.from(trace.z)}));
const keys = """ + json.dumps(keys) + """;
const roles = """ + json.dumps(roles) + """;
const radius = """ + str(PITCH_RADIUS_MM) + """;
const stroke = document.querySelector('#stroke');
const value = document.querySelector('#value');
const mode = document.querySelector('#view');
function move() {
  const shift = Number(stroke.value);
  const angle = shift/radius;
  const c = Math.cos(angle), s = Math.sin(angle);
  value.textContent = shift.toFixed(1) + ' mm | ' + (angle*180/Math.PI).toFixed(1) + ' deg pitch change';
  const updates = {y:[],z:[]}, indices = [];
  roles.forEach((role,index) => {
    if (role === 'actuator') {
      indices.push(index); updates.y.push(source[index].y); updates.z.push(source[index].z.map(z => z+shift));
    } else if (role === 'right_blade' || role === 'left_blade') {
      const sign = role === 'right_blade' ? 1 : -1;
      const {y,z} = source[index];
      indices.push(index);
      updates.y.push(y.map((coordinate,i) => c*coordinate-sign*s*z[i]));
      updates.z.push(z.map((coordinate,i) => sign*s*y[i]+c*coordinate));
    }
  });
  Plotly.restyle(graph,updates,indices);
}
function switchView() {
  const hidden = mode.value === 'gear' ? ['spinner','dome','barrel','housing']
                                       : mode.value === 'dome' ? ['spinner'] : [];
  const extent = mode.value === 'gear' ? 34 : mode.value === 'dome' ? 85 : 210;
  Plotly.restyle(graph,{visible:keys.map(key => !hidden.includes(key))});
  Plotly.relayout(graph,{'scene.xaxis.range':[-extent,extent],
                        'scene.yaxis.range':[-extent,extent],
                        'scene.zaxis.range':[-extent,extent]});
}
stroke.addEventListener('input',move);
mode.addEventListener('change',switchView);
move();
""",
    )
    destination = ROOT/"web/variable-pitch.html"
    destination.write_text(f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AeroForge | Variable pitch</title>
<style>
body{{font:16px system-ui;color:#142b43;background:#f5f9ff;margin:0}}
main{{max-width:1120px;margin:auto;padding:24px}} a{{color:#125782}}
h1{{font-size:clamp(34px,6vw,58px);letter-spacing:-.05em;margin:12px 0}}
.controls{{display:flex;flex-wrap:wrap;gap:24px;padding:16px;background:white;border-radius:18px}}
label{{display:block;font-weight:600}} output{{display:block;margin-top:6px}} select,input{{margin-top:8px}} img{{max-width:100%}}
</style>
<main><a href="./">AeroForge</a><h1>Variable-pitch propeller</h1>
<p>Move the piston to rotate both blade-root sectors. Open the dome or fit the spinner to inspect the assembly.</p>
<div class="controls"><div><label for="stroke">Axial piston travel (mm)</label>
<input id="stroke" type="range" min="-4" max="4" step=".1" value="0"><output id="value" for="stroke"></output></div>
<div><label for="view">Assembly view</label><select id="view"><option value="gear">Gears exposed</option>
<option value="dome">Dome exposed</option><option value="spinner">Spinner fitted</option></select></div></div>
{plot}
<p><a href="gear-detail.png">Gear close-up</a> · <a href="labelled-cutaway.png">Labelled dome cutaway</a> ·
<a href="variable-pitch-concept.f3d">Editable Fusion assembly</a></p>
<p>Conceptual kinematics. Hydraulic sizing, loaded gear contact, retention and aerodynamic performance remain unverified.</p>
</main></html>""", encoding="utf-8")


if __name__ == "__main__":
    build_public_viewer()
