"""AeroForge engineering dashboard."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError

import joblib
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from main import build_artifacts
from src.assistant import ask, offline_answer
from src.core import load_data, optimise
from src.engineering import Motor, aerodynamic_screen, manufacturing_screen, simulate_motor, structural_screen
from web_view import VIEWER_CONFIG, mesh_figure

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT/"outputs"
PREVIEW = "Historical preview"
ARCHIVE = "Archive study"

st.set_page_config(page_title="AeroForge AI · Engineering workspace", page_icon=":material/air:", layout="wide")
st.html("""
<style>
.stApp {background: radial-gradient(ellipse at 68% 0%, #e6f1fc 0%, #fcfdff 50%);}
.st-key-metrics > div > div > div {transition: box-shadow .2s ease, transform .2s ease;}
.st-key-hero {background: linear-gradient(150deg,#ffffffde,#eef5fc9c);
 border-radius: 24px; backdrop-filter: blur(12px); box-shadow: 0 14px 40px #214d7510;}
.st-key-assistant_launcher {position: fixed; bottom: 1.35rem; right: 1.5rem; z-index: 999;
 width: max-content !important; border-radius: 2rem; background: #f8fcffeb;
 padding: .25rem; box-shadow: 0 7px 24px #214d7530; backdrop-filter: blur(12px);}
@media (prefers-reduced-motion: reduce) { .st-key-metrics * {transition: none !important;} }
</style>""")


@st.cache_data
def read_json(path, modified):
    return json.loads(path.read_text(encoding="utf-8"))


def read(path):
    return read_json(path, path.stat().st_mtime_ns)


@st.cache_data
def read_frame(path, modified):
    return pd.read_csv(path)


def table(path):
    return read_frame(path, path.stat().st_mtime_ns)


@st.cache_resource
def model_for(path, modified):
    return joblib.load(path)


@st.cache_data
def cad_figure(path, modified, manufacturing=False):
    """Cache the current geometry and its camera configuration."""
    return mesh_figure(path, manufacturing=manufacturing)


catalog = [ARCHIVE, PREVIEW] if (OUTPUT/"archive/metrics.json").exists() else [PREVIEW]
st.sidebar.title("AeroForge AI")
dataset = st.sidebar.selectbox("Dataset", catalog, key="dataset")
saved = OUTPUT/"archive" if dataset == ARCHIVE else OUTPUT
metrics = read(saved/"metrics.json")
st.sidebar.caption(f"{metrics['designs']} historical design groups · {metrics['runs']} test runs")
pages = {
    "Overview": ":material/dashboard:", "Experimental data": ":material/science:",
    "Model validation": ":material/analytics:", "Inverse design": ":material/tune:",
    "CAD and Fusion": ":material/view_in_ar:", "Engineering": ":material/air:",
    "Aircraft mount": ":material/precision_manufacturing:",
    "Variable pitch": ":material/settings_motion_mode:",
    "Motor lab": ":material/electric_bolt:", "Manufacturing": ":material/construction:",
}
page = st.sidebar.radio("Workspace", list(pages), key="workspace", format_func=lambda value: f"{pages[value]} {value}")
edited = st.session_state.get("regenerated", {}).get(dataset)
artifact = Path(edited.name) if edited else saved
design = read(artifact/"optimised_propeller.json")
has_cad = (artifact/"cad_verification.json").exists()
if has_cad:
    verification = read(artifact/"cad_verification.json")
    has_cad = verification["design_id"] == design.get("design_id")
st.sidebar.caption(f"Design {design.get('design_id', 'awaiting supported geometry')}")
st.title(page)
st.caption(metrics["source_scope"])

if page == "Overview":
    if "reason" in design:
        st.info(design["reason"], title="Requested design unsupported")
    if has_cad:
        with st.container(key="metrics"):
            cols = st.columns(4)
            for col, label, value in zip(cols, ["Diameter", "Predicted thrust", "Predicted shaft power", "Predicted efficiency"],
                                         [f"{design['diameter_mm']:.1f} mm", f"{design['thrust_N']:.2f} N",
                                          f"{design['power_W']:.1f} W", f"{design['efficiency']:.1%}"]):
                col.metric(label, value, border=True)
        with st.container(key="hero", border=True):
            render = artifact/f"fusion-{design['design_id']}-studio.png"
            st.image(str(render if render.exists() else artifact/"propeller_render.png"),
                     alt=f"Rendered two-blade CAD study {design['design_id']}", width="stretch")
            st.button("Inspect propeller details", icon=":material/zoom_in:",
                      on_click=lambda: st.session_state.update(workspace="CAD and Fusion"))
            if (OUTPUT/"variable_pitch/manifest.json").is_file():
                st.button("Open variable-pitch assembly", icon=":material/settings_motion_mode:",
                          on_click=lambda: st.session_state.update(workspace="Variable pitch"))
    with st.container(border=True):
        st.markdown("#### Design brief")
        st.write(f"{design['requested_diameter_mm']:g} mm · two blades · {design['rpm']:,.0f} RPM · "
                 f"{design['air_speed_m_s']:g} m/s · minimum {design['target_thrust_N']:g} N")
        if design.get("diameter_fallback"):
            st.warning("The preview used a smaller diameter and missed the conservative thrust threshold.")

elif page == "Experimental data" and not (saved/"measurements.csv").exists():
    st.info("Experimental rows are available in a local build after acquiring the official UIUC data.")

elif page == "Experimental data":
    records = table(saved/"measurements.csv")
    selection = st.selectbox("Historical propeller", sorted(records.propeller.unique()), key="design_filter")
    selected = records[records.propeller == selection]
    st.plotly_chart(px.scatter(selected, x="J", y="CT", color="source", labels={"J":"Advance ratio","CT":"Measured thrust coefficient"}),
                    alt="Measured thrust coefficients across advance ratio for each wind-tunnel run")
    st.dataframe(selected, hide_index=True, alt="Experimental rows and source provenance")
    st.download_button("Download selected measurements", selected.to_csv(index=False), "measurements.csv")

elif page == "Model validation" and not (saved/"heldout_predictions.csv").exists():
    st.write("Published aggregate validation results")
    st.json(metrics.get("validation", metrics.get("nested_group_holdout")), expanded=1)

elif page == "Model validation":
    predicted = table(saved/"heldout_predictions.csv")
    if "holdout" in predicted:
        method = st.segmented_control("Held-out grouping", list(predicted.holdout.unique()), default="propeller", key="holdout")
        predicted = predicted[predicted.holdout == method]
        report = metrics["validation"].get(method, {})
    else:
        report = metrics["nested_group_holdout"]
    target = st.radio("Coefficient", ["CT", "CP"], horizontal=True, key="coefficient")
    fig = px.scatter(predicted, x=target, y=target+"_pred", color="propeller", hover_data=["source"],
                     labels={target:"Experimental",target+"_pred":"Held-out prediction"})
    if not predicted.empty:
        limits = [min(predicted[target].min(), predicted[target+"_pred"].min()), max(predicted[target].max(), predicted[target+"_pred"].max())]
        fig.add_shape(type="line", x0=limits[0], x1=limits[1], y0=limits[0], y1=limits[1], line=dict(dash="dash"))
    st.plotly_chart(fig, alt=f"Experimental and held-out predicted {target}, with the parity diagonal")
    st.json(report, expanded=1)
    st.caption(metrics.get("calibration_note", metrics.get("uncertainty_note", "")))

elif page == "Inverse design":
    with st.form("requirements"):
        a, b, c, d = st.columns(4)
        diameter = a.number_input("Diameter (mm)", min_value=100., value=345.)
        rpm = b.number_input("Speed (RPM)", min_value=100., value=6000.)
        speed = c.number_input("Incoming air (m/s)", min_value=.1, value=10.)
        thrust = d.number_input("Minimum thrust (N)", min_value=.1, value=5.)
        fallback = st.checkbox("Allow a smaller preview diameter", value=True) if dataset == PREVIEW else False
        regenerate = st.form_submit_button("Screen and regenerate CAD", type="primary", icon=":material/build:")
    if regenerate:
        try:
            with st.spinner("Screening supported geometry and rebuilding the solid"):
                model_path = saved/"model.joblib"
                model = model_for(model_path, model_path.stat().st_mtime_ns)
                if dataset == ARCHIVE:
                    from src.archive_data import load_thin_electric
                    from src.grouped import search
                    _, geometries, _ = load_thin_electric(ROOT/"data/raw")
                    candidate, sections, ranking = search(table(saved/"measurements.csv"), geometries, model, metrics, diameter, rpm, speed, thrust)
                else:
                    frame, geometries = load_data(ROOT/"data/preview")
                    candidate, sections, ranking = optimise(frame, geometries, model, metrics, diameter, rpm, speed, thrust, fallback)
                candidate.update(source_scope=metrics["source_scope"], dataset_sha256=metrics["dataset_sha256"], model=metrics["selected_model"])
                if sections is None:
                    st.warning(candidate["reason"])
                else:
                    runtime = ROOT/".runtime"
                    runtime.mkdir(exist_ok=True)
                    bundle = TemporaryDirectory(dir=runtime)
                    folder = Path(bundle.name)
                    build_artifacts(candidate, sections, folder, folder/"index.html")
                    ranking.to_csv(folder/"candidates.csv", index=False)
                    st.session_state.setdefault("regenerated", {})[dataset] = bundle
                    st.rerun()
        except (ValueError, OSError, RuntimeError) as error:
            st.error(str(error))
    st.json(design, expanded=1)
    if has_cad:
        blade = table(artifact/"optimised_blade_sections.csv")
        st.line_chart(blade, x="r_over_R", y="twist_deg", alt="Blade twist variation from root to tip")
        st.download_button("Download station geometry", blade.to_csv(index=False), "blade_sections.csv")

elif page == "CAD and Fusion" and has_cad:
    mesh = artifact/"propeller.stl"
    st.plotly_chart(cad_figure(mesh, mesh.stat().st_mtime_ns), key="cad_view", config=VIEWER_CONFIG,
                    alt="Propeller solid mesh with dedicated hub, blade root, and blade tip views")
    st.caption("Use the view menu for a close-up. Drag to orbit and scroll to zoom.")
    buttons = st.columns(4)
    for button, label, name in zip(buttons, ["STEP", "GLB", "Section coordinates", "Offline viewer"],
                                   ["propeller.step", "propeller.glb", "section_points.json", "index.html"]):
        path = artifact/name if name != "index.html" or edited else ROOT/"web"/("archive.html" if dataset == ARCHIVE else "index.html")
        if path.exists():
            button.download_button(label, path.read_bytes(), path.name)
    native = artifact/f"fusion-{design['design_id']}.f3d"
    if native.exists():
        st.download_button("Editable Fusion archive", native.read_bytes(), native.name, type="primary")
    st.subheader("Blade section")
    stations = table(artifact/"optimised_blade_sections.csv")
    payload = read(artifact/"section_points.json")
    station = st.select_slider("Distance from shaft, as a percentage of radius",
                               options=list(stations.index), value=len(stations)*2//3,
                               format_func=lambda index: f"{stations.at[index, 'r_over_R']:.0%}")
    length = design["diameter_mm"]/2
    radial, chord, twist = (stations.at[station, column]
                            for column in ("r_over_R", "chord_over_R", "twist_deg"))
    metrics_row = st.columns(3)
    metrics_row[0].metric("Radial station", f"{radial*length:.2f} mm", border=True)
    metrics_row[1].metric("Chord", f"{chord*length:.2f} mm", border=True)
    metrics_row[2].metric("Twist", f"{twist:.2f}°", border=True)
    points = payload["profiles"][station]
    closed = points + points[:1]
    _, chordwise, axial = zip(*closed)
    figure = go.Figure(go.Scatter(x=chordwise, y=axial, mode="lines",
                                 line=dict(color="#176295", width=3), fill="toself"))
    figure.update_layout(xaxis_title="Tangential position (mm)", yaxis_title="Axial position (mm)",
                         yaxis=dict(scaleanchor="x", scaleratio=1), height=315,
                         margin=dict(l=8, r=8, t=12, b=8))
    st.plotly_chart(figure, key="blade_station_outline",
                    alt="True-scale outline of the chosen propeller section, including its twist")
    st.caption(f"Hub diameter {2*payload['hub_radius_mm']:.2f} mm · Hub height "
               f"{payload['hub_height_mm']:.2f} mm · Shaft bore diameter {2*payload['bore_radius_mm']:.2f} mm")
    with st.expander("CAD verification"):
        st.json(verification)

elif page == "Variable pitch":
    from src.variable_pitch import governor_trace, load_parts, pitch_figure, pitch_state

    parts_dir = OUTPUT/"variable_pitch"
    st.caption("The piston moves two racks that mesh with the blade-root gear sectors. The inner dome tapers around a cylindrical piston bore.")
    if not (parts_dir/"manifest.json").is_file():
        st.info("The variable-pitch component bundle is unavailable.")
    else:
        @st.cache_resource
        def pitch_parts(path, version):
            return load_parts(path)

        view = st.segmented_control("Assembly", ["Gears exposed", "Cutaway", "Dome exposed", "Spinner fitted"],
                                    default="Gears exposed")
        labels = st.checkbox("Label mechanism", value=True)
        control = st.radio("Pitch control", ["Manual piston travel", "Governor demonstration"], horizontal=True)
        phase = st.slider("Shaft orientation (degrees)", 0, 360, 0)
        if control == "Governor demonstration":
            trace = governor_trace()
            time = st.slider("Simulation time (s)", 0., 6., 2., .01)
            row = trace.iloc[round(100*time)]
            stroke = float(row["Stroke (mm)"])
            st.metric("Simulated RPM", f"{row['RPM']:,.0f}")
            st.caption("Illustrative governor response to a torque step. Motor and propeller load coefficients are assumptions.")
            st.line_chart(trace,x="Time (s)",y=["RPM","Target RPM"],alt="Simulated RPM returns toward its setpoint after a torque step")
        else:
            stroke = st.slider("Axial piston travel (mm)", -4., 4., 0., .1)
        state = pitch_state(stroke)
        a,b,c = st.columns(3)
        a.metric("Piston travel", f"{stroke:+.2f} mm")
        b.metric("Both blades, pitch change", f"{state['blade_delta_deg']:+.1f}°")
        c.metric("Approx. pitch at 75% radius", f"{state['station_pitch_deg']:.1f}°")
        st.plotly_chart(pitch_figure(pitch_parts(parts_dir, (parts_dir/"manifest.json").stat().st_mtime_ns),
                                     stroke, phase, view or "Gears exposed", labels),
                        key="variable_pitch_view",config=VIEWER_CONFIG,
                        alt="Propeller pitch mechanism with exposed racks and blade-root gear sectors")
        archive = parts_dir/"variable-pitch-concept.f3d"
        if archive.exists():
            st.download_button("Editable Fusion pitch assembly",archive.read_bytes(),archive.name)
        st.caption("Ideal motion study. Governor hydraulics, sealing, contact loads, fatigue, retention and operating pitch limits require separate engineering.")

elif page == "Aircraft mount" and has_cad:
    from src.mount import assembly_figure, mount_spec, shaft_motion

    spec = mount_spec(design)
    st.info("Concept interface with assumed aircraft-side dimensions. The simulation drives an ideal shaft joint.")
    left, right = st.columns(2)
    mode = left.radio("Assembly view", ["Installed", "Exploded"], horizontal=True)
    close = right.checkbox("Focus on mount", value=True)
    default_speed = max(500, min(7000, int(design["rpm"]//100*100)))
    target = st.slider("Simulated target speed (RPM)", 500, 7000, default_speed, 100)
    time = st.slider("Simulation time (s)", 0., 4., .25, .01)
    motion = shaft_motion(design, target)
    sample = motion.iloc[round(time*100)]
    clearance = spec["clearance_mm"]
    speed_card, angle_card, clearance_card = st.columns(3)
    speed_card.metric("Simulated speed", f"{sample['Speed (RPM)']:,.0f} RPM", border=True)
    angle_card.metric("Shaft angle", f"{sample['Angle (deg)']:.1f}°", border=True)
    clearance_card.metric("Concept diametral clearance", f"{clearance:.2f} mm", border=True)
    mesh = artifact/"propeller.stl"
    fig = assembly_figure(mesh, spec, sample["Angle (deg)"], 15 if mode == "Exploded" else 0,
                          close_up=close)
    st.plotly_chart(fig, key="mount_view", config=VIEWER_CONFIG,
                    alt="Aircraft adapter and motor housing with the propeller on a coaxial drive shaft")
    st.line_chart(motion, x="Time (s)", y=["Speed (RPM)", "Target (RPM)"],
                  alt="Simulated shaft speed under a target speed and load disturbance")
    st.caption(spec["assumptions"])
    st.download_button("Mount dimensions (JSON)", json.dumps(spec, indent=2), "aircraft_mount.json")
    native_mount = artifact/f"fusion-{design['design_id']}-aircraft-mount.f3d"
    if native_mount.exists():
        st.download_button("Fusion assembly with revolute joint", native_mount.read_bytes(), native_mount.name)

elif page == "Engineering" and has_cad:
    sections = table(artifact/"optimised_blade_sections.csv")
    aero, span = aerodynamic_screen(design, sections)
    profiles = read(artifact/"section_points.json")["profiles"]
    st.subheader("Aerodynamic screen")
    st.metric("Simulated thrust", f"{aero['thrust_N']:.2f} N", border=True)
    st.caption(aero["method"])
    st.line_chart(span, x="radius_m", y="axial_load_N_m_per_blade", alt="Estimated spanwise axial load per blade")
    st.json(aero)
    review_dir = OUTPUT/"archive/aerodynamic_review"
    review_path = review_dir/"aerodynamic_review.json"
    if review_path.is_file():
        review = read(review_path)
        if review["parent_design_id"] == design["design_id"]:
            st.info("The assumed-polar simulation has been checked against nearby UIUC parent runs. Physical thrust acceptance remains unsupported.")
            checks = []
            for row in review["parent_comparison"]:
                ct, cp = row["interpolated_measured_CT_CP"]
                ct_sim, cp_sim = row["assumed_polar_CT_CP"]
                checks.append({"APC parent":row["product"], "UIUC CT":ct, "Simulated CT":ct_sim,
                               "UIUC CP":cp, "Simulated CP":cp_sim})
            st.dataframe(checks, hide_index=True, alt="UIUC coefficients and assumed-polar simulation for the two nearby parent designs")
            trial_id = review["study_id"]
            fusion_view = review_dir/f"fusion-{trial_id}-viewport.png"
            st.image(str(fusion_view if fusion_view.exists() else review_dir/"propeller_render.png"),
                     alt="Separate trial CAD study showing the smaller hub and revised inboard transition")
            st.download_button("Download hub-transition study STEP", (review_dir/"propeller.step").read_bytes(),
                               "propeller-hub-transition.step")
            trial_archive = review_dir/f"fusion-{trial_id}.f3d"
            if trial_archive.exists():
                st.download_button("Download hub-transition Fusion model", trial_archive.read_bytes(), trial_archive.name)
    st.subheader("Structural screen")
    density = st.number_input("Assumed material density (kg/m³)", min_value=100., value=1700., key="density")
    st.json(structural_screen(design, profiles, span, density))

elif page == "Motor lab":
    st.caption("DC-equivalent simulation with quadratic propeller loading and a torque disturbance at 2 s.")
    x, y, z, w = st.columns(4)
    target = x.number_input("Target (RPM)", min_value=100., value=float(design["rpm"]), key="motor_target")
    kp = y.number_input("Proportional gain", min_value=0., value=.085, format="%.4f", key="kp")
    ki = z.number_input("Integral gain", min_value=0., value=.18, format="%.4f", key="ki")
    kd = w.number_input("Derivative gain", min_value=0., value=.0004, format="%.4f", key="kd")
    supply = st.slider("Supply voltage (V)", 8, 60, 32, key="supply")
    load = float(design.get("torque_Nm", 0))
    st.caption(f"Reference shaft torque from the surrogate is {load:.3f} N·m at {design['rpm']:,.0f} RPM.")
    response = simulate_motor(Motor(supply_V=supply), target, (kp, ki, kd), load, design["rpm"])
    st.line_chart(response, x="Time (s)", y=["Speed (RPM)", "Target (RPM)"], alt="Simulated speed and target after step input and load disturbance")
    st.line_chart(response, x="Time (s)", y="Current (A)", alt="Simulated motor current including limit response")
    st.download_button("Download simulation", response.to_csv(index=False), "motor_response.csv")

elif page == "Manufacturing" and has_cad:
    st.info("Concept setup and inspection review. Machine, fixture and tool access remain unverified.")
    mesh = artifact/"propeller.stl"
    st.plotly_chart(cad_figure(mesh, mesh.stat().st_mtime_ns, manufacturing=True), key="manufacturing_view",
                    alt="Animated stock envelope and upper and lower setup viewpoints")
    process = manufacturing_screen(verification, design, stock_allowance_mm=3)
    st.write("Concept stock envelope (mm)", [round(x, 2) for x in process["concept_stock_envelope_mm"]])
    for i, step in enumerate(process["process"], start=1):
        st.write(f"{i}. {step}")
else:
    st.info("This request has no active CAD geometry.")

with st.container(key="assistant_launcher"):
    with st.popover("Assistant", icon=":material/chat:", key="assistant", on_change="rerun") as assistant:
        if assistant.open:
            providers = ["Project facts", "Ollama (local)"]
            if os.environ.get("OPENAI_API_KEY"):
                providers.append("OpenAI (cloud)")
            provider = st.selectbox("Answer source", providers, key="assistant_provider")
            if provider == "OpenAI (cloud)":
                st.caption("Submitting a question sends it and the displayed project context to OpenAI.")
            histories = st.session_state.setdefault("assistant_histories", {})
            history_context = (dataset, design.get("design_id"), provider)
            history = histories.setdefault(history_context, [])
            for message in history[-6:]:
                with st.chat_message(message["role"]):
                    st.markdown(message["content"])
            with st.form("assistant_question", clear_on_submit=True):
                question = st.text_input("Ask about this design", max_chars=1000, key="question")
                send = st.form_submit_button("Send", icon=":material/send:")
            if send and question.strip():
                try:
                    with st.spinner("Preparing an answer"):
                        answer = ask(provider, question.strip(), design, metrics, history)
                except (OSError, URLError, ValueError, KeyError) as error:
                    answer = f"The selected provider is unavailable ({type(error).__name__}). " + offline_answer(question, design, metrics)
                history.extend([{"role":"user","content":question.strip()},{"role":"assistant","content":answer}])
                st.rerun()
