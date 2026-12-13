# AeroForge AI

AeroForge links public UIUC wind-tunnel measurements to grouped propeller models, inverse design, and editable Fusion geometry. The 345 mm component is an engineering concept for design review.

[Live GitHub Pages site](https://richwokello.github.io/AeroForge_AI/) · [Interactive variable-pitch assembly](https://richwokello.github.io/AeroForge_AI/variable-pitch.html)

## Run locally

Use Python 3.12. On Windows, `start_windows.bat` starts the Streamlit workspace. The archive study and the six-design historical preview are included.

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m streamlit run app.py
```

Open the [345 mm offline viewer](web/archive.html) or [historical preview viewer](web/index.html) in a browser. In Streamlit, **Inverse design** screens new operating points and builds downloadable CAD and an offline viewer for that session. Archive regeneration requires the official local source files.

## Reproduce the archive study

```powershell
.venv/Scripts/python.exe download_data.py
.venv/Scripts/python.exe main.py --full
```

The downloader verifies UIUC's complete archive against its published MD5. It verifies APC's February 2026 geometry archive and both reference airfoil files against pinned SHA-256 hashes from the official downloads. To use manually acquired archives, place them in `data/raw/` and rerun the downloader. Running `main.py` without `--full` executes the original preview path.

The complete UIUC archive contains four volumes. Training used **3,210 forward-flight observations across 24 designs and 176 runs**. Volume 1 contributed 757 observations from seven APC Slow Flyer designs. Volume 4 contributed 2,453 observations from all 17 released Thin Electric designs. Volumes 2 and 3 are inventoried and outside this particular training join. The released Volume 4 files identify the 16×12 design where the accompanying paper's summary table lists 16×6.

APC PE0 files supply geometry proxies in inches and degrees. The terminal station supplies the manufacturer design radius. Every fitted performance label comes from a UIUC wind tunnel. The test specimens' true diameters and exact revisions remain unverified. UIUC E63 and NACA 4412 coordinates with APC thickness and transition metadata define the concept sections. The exact APC mold profiles remain unverified.

## Executed results

**Design `2012606d8abd`** is a 345 mm, two-blade concept evaluated at 6,000 RPM and 10 m/s. The inverse search selected a new planform using a 39.75% APC 13×6.5E and 60.25% APC 14×7E blend. The parent diameter groups bracket the request, with supporting runs at the requested advance ratio and RPM.

| Evidence | Result |
|---|---:|
| Surrogate predicted thrust | 12.45 N |
| Surrogate predicted shaft power | 193.59 W |
| Surrogate predicted efficiency | 64.3% |
| Archival lower-thrust screening estimate | 6.70 N |
| Separate blade-element simulation with assumed polars | 8.81 N |
| Nominal blade stress estimate at assumed density 1,700 kg/m³ | 6.87 MPa |

**The 5 N requirement remains unsupported for the physical component.** The archival bound assumes exchangeable historical design groups. The candidate uses an interpolated geometry drawn from manufacturer proxies. Material allowables, root stress concentrations, fatigue, vibration, and aerodynamic transfer to the actual CAD still require independent validation.

The follow-up aerodynamic check interpolated UIUC coefficients from runs on both APC parent designs at the target advance ratio and RPM. The assumed-polar model was about 30% low in thrust coefficient and 27% low in power coefficient for both parents. Both manufacturer files specify a 20.32 mm hub diameter, versus 65.55 mm on the original concept. A separate 36 mm hub and inboard-loft trial preserves the archived blade stations. The trial raises the nominal root stress screen from 6.87 MPa to 16.48 MPa and has no demonstrated aerodynamic gain. [Aerodynamic review](outputs/archive/aerodynamic_review/aerodynamic_review.json) · [Hub trial Fusion model](outputs/archive/aerodynamic_review/fusion-62ffb947c9a5.f3d)

Design-group CT/CP MAE was **0.00699/0.00415**, compared with **0.03589/0.01425** for the mean baseline. Family and volume holdouts share the same split in this dataset. Their CT/CP MAE was **0.06009/0.04647**, compared with **0.03578/0.01621** for the mean baseline. [Full metrics and join audit](outputs/archive/metrics.json) · [Engineering report](outputs/archive/engineering_screen.json)

## Fusion and the dashboard

[Editable Fusion archive](outputs/archive/fusion-2012606d8abd.f3d) · [STEP](outputs/archive/propeller.step) · [GLB](outputs/archive/propeller.glb) · [Section payload](outputs/archive/section_points.json) · [Fusion verification](outputs/archive/fusion-2012606d8abd-verification.json)

The Fusion Python API rebuilt the section points as native spline sketches and blade lofts. The joined solid has 79 timeline entries and 21 user parameters for station positions and hub/bore dimensions. For a regenerated section payload, run the script under `fusion/AeroForge/` through Fusion's **Scripts and Add-ins**.

![Local Autodesk Fusion render of the 345 mm concept](outputs/archive/fusion-2012606d8abd-studio.png)

![Live Streamlit overview showing the selected concept and its performance predictions](docs/screenshots/dashboard.png)

[CAD workspace screenshot](docs/screenshots/cad-viewer.png) · [Motor lab screenshot](docs/screenshots/motor-lab.png) · [Mobile overview](docs/screenshots/dashboard-mobile.png)

Use **Inspect propeller details** on the dashboard to open the 3D view presets and blade section slider. The slider shows the actual section outline, chord and twist at the selected radial station. [Inspection sheet](outputs/archive/propeller_inspection.png) · [Fusion hub close-up](outputs/archive/fusion-2012606d8abd-hub-detail.png) · [Fusion blade close-up](outputs/archive/fusion-2012606d8abd-blade-detail.png)

The **Aircraft mount** workspace shows an illustrative aircraft adapter, motor housing, coaxial shaft, drive flange and retainer. Inspect the installed or exploded assembly and scrub the motor simulation to see shaft speed and rotation. In Fusion, the grounded motor and adapter stay fixed while the rotor turns on an as-built revolute joint. The adapter dimensions are assumptions pending aircraft geometry, motor specifications and attachment loads. [Fusion mount assembly](outputs/archive/fusion-2012606d8abd-aircraft-mount.f3d) · [Assembly view](outputs/archive/fusion-2012606d8abd-aircraft-mount.png) · [Motion verification](outputs/archive/aircraft_mount_verification.json)

Streamlit includes a motor PID lab, aerodynamic and structural screens, and a conceptual CNC setup review with stock and setup animations. Fixture geometry, machine capabilities, clearance, material allowables, and inspection requirements must be established before progressing to CAM and powered validation.

The floating assistant reads saved results for thrust and acceptance questions. Select Ollama to use a local model for qualitative questions. `AEROFORGE_OLLAMA_MODEL` defaults to `llama3.2:3b`. Setting `OPENAI_API_KEY` on the app server enables the optional cloud provider, with an optional `AEROFORGE_OPENAI_MODEL` override. Open-ended requests to the cloud option send the question and displayed project context.

## Variable-pitch propeller

Open **Variable pitch → Gears exposed** to see the two blade-root gear sectors and the opposed axial racks driven by the piston. **Cutaway**, **Dome exposed** and **Spinner fitted** show the near-conical dome, its internal cylindrical piston bore and its separate outer fairing. The 345 mm assembly reuses the blades from hub study `62ffb947c9a5`. The linked CAD motion uses rack travel divided by the sector pitch radius, so 3 mm of travel gives about 15.6° of pitch change. [Gear detail](outputs/variable_pitch/gear-detail.png)

The governor demonstration uses an assumed torque disturbance and ideal actuator dynamics. Hydraulic sizing, blade retention, interference in service, travel stops, actual operating limits, and aerodynamic performance at changed pitch remain open. Rebuild the component files with `python -m src.variable_pitch`. [Editable Fusion assembly](outputs/variable_pitch/variable-pitch-concept.f3d) · [Labelled cutaway](outputs/variable_pitch/labelled-cutaway.png) · [Fusion verification](outputs/variable_pitch/fusion-verification.json) · [FAA propeller system reference](https://www.faa.gov/sites/faa.gov/files/regulations_policies/handbooks_manuals/aviation/FAA-H-8083-32-AMT-Powerplant-Vol-2.pdf#page=66)

## Deployment

GitHub Actions runs the tests. GitHub Pages publishes the static home page, both propeller viewers, and the interactive variable-pitch assembly. The source archives, transcribed preview input files, and row-level measurement and prediction tables stay local. The public project includes the generated CAD, models, aggregate results, and reproducible download and analysis scripts. For Streamlit Community Cloud, select `app.py` and Python 3.12. Experimental row browsing and archive-backed regeneration require a local full run.

## Sources

- [UIUC Propeller Database and archive](https://m-selig.ae.illinois.edu/props/propDB.html)
- [UIUC Volume 4 release](https://m-selig.ae.illinois.edu/props/volume-4/propDB-volume-4.html) and [Dantsker et al., AIAA 2022-4020](https://m-selig.ae.illinois.edu/pubs/DantskerCaccamoDetersSelig-2022-AIAA-Paper-2022-4020-APCEPropTestsVol4.pdf)
- [APC official geometry downloads](https://www.apcprop.com/technical-information/file-downloads/)
- UIUC airfoil coordinates for [E63](https://m-selig.ae.illinois.edu/ads/coord/e63.dat) and [NACA 4412](https://m-selig.ae.illinois.edu/ads/coord/naca4412.dat)
