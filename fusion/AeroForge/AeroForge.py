"""Reconstruct the exact exported section points as native Fusion timeline features."""
import hashlib
import json
import traceback
from pathlib import Path

import adsk.core as core
import adsk.fusion as fusion


def construct(payload, output, section_mode="spline"):
    output = Path(output)
    raw = payload if isinstance(payload, bytes) else payload.encode("utf-8")
    data = json.loads(raw)
    if data["units"] != "mm" or len(data["profiles"]) < 2:
        raise ValueError("Expected radial section coordinates in millimetres.")
    app = core.Application.get()
    app.documents.add(core.DocumentTypes.FusionDesignDocumentType)
    design = fusion.Design.cast(app.activeProduct)
    design.designType = fusion.DesignTypes.ParametricDesignType
    root = design.rootComponent
    root.attributes.add("AeroForge", "design_id", data["design_id"])
    point = core.Point3D.create
    expr = core.ValueInput.createByString
    operations = fusion.FeatureOperations

    def length(name, value):
        design.userParameters.add(name, expr(f"{value:.12g} mm"), "mm", "AeroForge reference")

    length("hubDiameter", 2 * data["hub_radius_mm"])
    length("hubHeight", data["hub_height_mm"])
    length("boreDiameter", 2 * data["bore_radius_mm"])
    for i, points in enumerate(data["profiles"]):
        length(f"station{i + 1:02d}", points[0][0])

    def profile(points, sign, i):
        plane_input = root.constructionPlanes.createInput()
        prefix = "-" if sign < 0 else ""
        plane_input.setByOffset(root.yZConstructionPlane, expr(f"{prefix}station{i+1:02d}"))
        plane = root.constructionPlanes.add(plane_input)
        sketch = root.sketches.add(plane)
        sketch.name = f"Blade {1 if sign > 0 else 2} section {i+1:02d}"
        sketch.isComputeDeferred = True
        positions = [sketch.modelToSketchSpace(point(sign*x/10, sign*y/10, z/10)) for x, y, z in points]
        if section_mode == "spline":
            # Source loop starts at leading edge and its midpoint is the trailing edge.
            middle = len(positions) // 2
            for segment in (positions[:middle+1], positions[middle:] + positions[:1]):
                fit = core.ObjectCollection.create()
                for position in segment:
                    fit.add(position)
                sketch.sketchCurves.sketchFittedSplines.add(fit)
        else:
            lines = sketch.sketchCurves.sketchLines
            for index, position in enumerate(positions):
                lines.addByTwoPoints(position, positions[(index+1) % len(positions)])
        sketch.isComputeDeferred = False
        if sketch.profiles.count != 1:
            raise RuntimeError(f"{sketch.name}: expected one closed section")
        sketch.isVisible = False
        plane.isLightBulbOn = False
        return sketch.profiles.item(0)

    lofts = root.features.loftFeatures
    blades = core.ObjectCollection.create()
    for sign in (1, -1):
        sections = [profile(points, sign, i) for i, points in enumerate(data["profiles"])]
        loft = lofts.createInput(operations.NewBodyFeatureOperation)
        for section in sections:
            loft.loftSections.add(section)
        loft.isSolid = True
        feature = lofts.add(loft)
        feature.name = f"Blade {blades.count + 1} section loft"
        blades.add(feature.bodies.item(0))

    def circular_feature(name, parameter, radius, operation, extent):
        sketch = root.sketches.add(root.xYConstructionPlane)
        sketch.name = name + " profile"
        circle = sketch.sketchCurves.sketchCircles.addByCenterRadius(sketch.originPoint, radius/10)
        dimension = sketch.sketchDimensions.addDiameterDimension(circle, point(radius/6, radius/6, 0))
        dimension.parameter.expression = parameter
        extrudes = root.features.extrudeFeatures
        feature_input = extrudes.createInput(sketch.profiles.item(0), operation)
        feature_input.setSymmetricExtent(expr(extent), True)
        feature = extrudes.add(feature_input)
        feature.name = name
        return feature

    hub = circular_feature("Hub", "hubDiameter", data["hub_radius_mm"],
                           operations.NewBodyFeatureOperation, "hubHeight").bodies.item(0)
    combines = root.features.combineFeatures
    join = combines.createInput(hub, blades)
    join.operation = operations.JoinFeatureOperation
    combines.add(join).name = "Join blades to hub"
    circular_feature("Shaft bore", "boreDiameter", data["bore_radius_mm"],
                     operations.CutFeatureOperation, "hubHeight * 3")
    if root.bRepBodies.count != 1 or not root.bRepBodies.item(0).isSolid:
        raise RuntimeError("Expected one solid after joining blades and cutting the bore.")
    body = root.bRepBodies.item(0)
    body.name = "Two-blade propeller"
    box = body.boundingBox
    verification = {
        "design_id": data["design_id"], "section_payload_sha256": hashlib.sha256(raw).hexdigest(),
        "section_mode": section_mode, "timeline_entries": design.timeline.count,
        "parameters": design.userParameters.count, "body_count": root.bRepBodies.count,
        "volume_mm3": body.volume * 1000,
        "bounding_box_mm": [10*(getattr(box.maxPoint, a)-getattr(box.minPoint, a)) for a in "xyz"],
    }
    stem = "fusion-" + data["design_id"]
    archive = output / (stem + ".f3d")
    export = design.exportManager
    if not export.execute(export.createFusionArchiveExportOptions(str(archive), root)):
        raise RuntimeError("Fusion archive export failed.")
    viewport = app.activeViewport
    viewport.fit()
    viewport.refresh()
    verification["viewport_capture"] = viewport.saveAsImageFile(str(output / (stem + "-viewport.png")), 1800, 1050)
    (output / (stem + "-verification.json")).write_text(json.dumps(verification, indent=2), encoding="utf-8")
    return verification


def run(context):
    app = core.Application.get()
    ui = app.userInterface
    try:
        dialog = ui.createFileDialog()
        dialog.title = "Select section_points.json"
        dialog.filter = "JSON (*.json)"
        if dialog.showOpen() == core.DialogResults.DialogOK:
            path = Path(dialog.filename)
            result = construct(path.read_bytes(), path.parent)
            ui.messageBox(f"Exported Fusion design {result['design_id']}.")
    except Exception:
        ui.messageBox(traceback.format_exc())

def queue_studio_renders(design_id, output):
    """Queue local Fusion renders for the active, identity-checked solid."""
    app = core.Application.get()
    design = fusion.Design.cast(app.activeProduct)
    tag = design.rootComponent.attributes.itemByName("AeroForge", "design_id")
    if not tag or tag.value != design_id:
        raise ValueError("Active Fusion document does not match the requested render.")
    render_manager = design.renderManager
    scene = render_manager.sceneSettings
    scene.isGroundDisplayed = True
    scene.isGroundReflections = True
    scene.groundRoughness = .45
    render = render_manager.rendering
    render.resolution = fusion.RenderResolutions.Mobile1920x1080RenderResolution
    render.renderQuality = 85
    main = app.activeViewport.camera
    center = main.target
    distance = main.eye.distanceTo(center)
    outputs = []
    views = (("studio", (0.24,-.78,.58)), ("axial", (.09,-.30,.95)))
    for name, direction in views:
        camera = app.activeViewport.camera
        camera.eye = core.Point3D.create(*[getattr(center, a)+distance*d for a,d in zip("xyz", direction)])
        camera.target = center
        camera.upVector = core.Vector3D.create(0, 0, 1)
        target = Path(output)/f"fusion-{design_id}-{name}.png"
        future = render.startLocalRender(str(target), camera)
        outputs.append({"file": str(target), "state": str(future.renderState)})
    return outputs
