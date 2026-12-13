# Codex handoff — continue from the working code

Read README.md and implementation_status.md before modifying anything. Preserve the working preview and tests. This is an executed prototype, not a completed industrial design.

Priority 1: acquire official archive locally, inspect all volumes and file schemas, add an exact geometry/performance join for verified two-blade Thin Electric designs around 345 mm. Verify true diameters, geometry units and actual airfoil coordinates from source documentation; avoid mixing APC computed data with measured UIUC data. Keep per-volume/run provenance and record match counts. Never silently substitute synthetic data. Add dataset-aware tests.

Priority 2: improve validation with family and volume holdouts, tune on inner folds, compare baselines, measure extrapolation support jointly in geometry and operating conditions and use group-calibrated uncertainty where defensible. Improve inverse design on validated geometric support; no forced success. Re-run the complete pipeline and record actual metrics. The current fallback chose an existing planform and failed the conservative thrust criterion.

Priority 3: run the provided Fusion script or import the STEP. Improve smooth lofting, accurate sections, blade root transitions and geometry validation. Save native F3D and genuine Fusion renders only after actual execution. Build a verified manufacturing feasibility workflow; no G-code without real machine/workholding details. Independent aerodynamic and structural verification before any rotating prototype. Never claim fabrication or testing unless performed.

Priority 4: run Streamlit, visually inspect and improve the UI, add full interactive CAD regeneration and a project-grounded optional AI assistant, control engineering and physics-based aerodynamic validation. Add deployment workflows only after testing. Keep browser and Streamlit design identifiers synchronised.

Maintain `implementation_status.md`, preserve provenance and report blockers. Do not fabricate data, results or Fusion renders. Do not overwrite unrelated Git history or commit secrets. Execute feasible steps, fix errors, and produce an honest completion summary.
