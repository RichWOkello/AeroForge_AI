"""Build an isolated propulsion assembly and exercise its Fusion revolute joint."""
import json
import math
from pathlib import Path

import adsk.core as core
import adsk.fusion as fusion


def construct_mount(output):
    output = Path(output)
    spec = json.loads((output/"aircraft_mount.json").read_bytes())
    section = json.loads((output/"section_points.json").read_bytes())
    if section["design_id"] != spec["design_id"]:
        raise ValueError("The propeller and mount design IDs differ.")

    app = core.Application.get()
    app.documents.add(core.DocumentTypes.FusionDesignDocumentType)
    design = fusion.Design.cast(app.activeProduct)
    design.designType = fusion.DesignTypes.ParametricDesignType
    root = design.rootComponent
    root.attributes.add("AeroForge", "assembly_design_id", spec["design_id"])
    identity = core.Matrix3D.create
    expr = core.ValueInput.createByString
    point = core.Point3D.create
    fixed = root.occurrences.addNewComponent(identity())
    fixed.component.name = "Fixed aircraft interface and motor housing"
    fixed.isGrounded = True
    rotor = root.occurrences.addNewComponent(identity())
    rotor.component.name = "Rotor, retention and propeller"
    propeller = rotor.component.occurrences.addNewComponent(identity())
    propeller.component.name = "Selected propeller " + spec["design_id"]
    importer = app.importManager
    options = importer.createSTEPImportOptions(str(output/"propeller.step"))
    if not importer.importToTarget(options, propeller.component):
        raise RuntimeError("Fusion could not import the selected propeller STEP.")

    for part in spec["parts"]:
        component = (fixed if part["fixed"] else rotor).component
        plane_input = component.constructionPlanes.createInput()
        plane_input.setByOffset(component.xYConstructionPlane, expr(f"{part['bottom']} mm"))
        plane = component.constructionPlanes.add(plane_input)
        sketch = component.sketches.add(plane)
        sketch.name = part["name"] + " profile"
        circles = sketch.sketchCurves.sketchCircles
        circles.addByCenterRadius(point(0, 0, 0), part["outer"]/10)
        hole_count = 0
        if part["inner"]:
            circles.addByCenterRadius(point(0, 0, 0), part["inner"]/10)
            hole_count += 1
        if part["name"] == "Airframe adapter plate":
            spacing = spec["bolt_circle_diameter_mm"]/20
            for x, y in ((spacing, 0), (0, spacing), (-spacing, 0), (0, -spacing)):
                circles.addByCenterRadius(point(x,y,0), spec["bolt_hole_diameter_mm"]/20)
            hole_count += 4
        profile = next((profile for profile in sketch.profiles
                        if profile.profileLoops.count == 1+hole_count), None)
        if not profile:
            raise RuntimeError("Could not resolve sketch profile for " + part["name"])
        extrudes = component.features.extrudeFeatures
        extrude = extrudes.createInput(profile, fusion.FeatureOperations.NewBodyFeatureOperation)
        length = fusion.DistanceExtentDefinition.create(expr(f"{part['top']-part['bottom']} mm"))
        extrude.setOneSideExtent(length, fusion.ExtentDirections.PositiveExtentDirection)
        feature = extrudes.add(extrude)
        feature.name = part["name"]
        feature.bodies.item(0).name = part["name"]
        plane.isLightBulbOn = False
        sketch.isVisible = False

    joints = root.asBuiltJoints
    geometry = fusion.JointGeometry.createByPoint(root.originConstructionPoint)
    joint_input = joints.createInput(fixed, rotor, geometry)
    if not joint_input.setAsRevoluteJointMotion(fusion.JointDirections.ZAxisJointDirection):
        raise RuntimeError("Could not define the shaft revolute joint.")
    joint = joints.add(joint_input)
    joint.name = "Propeller shaft rotation"
    motion = fusion.RevoluteJointMotion.cast(joint.jointMotion)
    fixed_before = list(fixed.transform2.asArray())
    rotor_before = list(rotor.transform2.asArray())
    test_angle = math.pi/3
    motion.rotationValue = test_angle
    app.activeViewport.refresh()
    measured = motion.rotationValue
    fixed_after = list(fixed.transform2.asArray())
    rotor_after = list(rotor.transform2.asArray())
    motion.rotationValue = 0
    rotor_moved = max(abs(a-b) for a,b in zip(rotor_before, rotor_after)) > .1
    mount_fixed = max(abs(a-b) for a,b in zip(fixed_before, fixed_after)) < 1e-8
    if not (math.isclose(measured, test_angle, abs_tol=1e-5) and rotor_moved and mount_fixed):
        raise RuntimeError("Fusion did not move the rotor while keeping the adapter fixed.")

    archive = output/f"fusion-{spec['design_id']}-aircraft-mount.f3d"
    manager = design.exportManager
    if not manager.execute(manager.createFusionArchiveExportOptions(str(archive), root)):
        raise RuntimeError("Could not export Fusion assembly.")
    viewport = app.activeViewport
    viewport.fit()
    viewport.refresh()
    viewport.saveAsImageFile(str(archive.with_suffix(".png")), 1800, 1050)
    report = {"design_id": spec["design_id"], "joint": joint.name, "axis": "+Z",
              "degrees_of_freedom": 1, "tested_rotation_degrees": math.degrees(measured),
              "timeline_entries": design.timeline.count, "fixed_occurrence_grounded": fixed.isGrounded,
              "rotor_transform_changed": rotor_moved, "airframe_transform_unchanged": mount_fixed}
    (output/"aircraft_mount_verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
