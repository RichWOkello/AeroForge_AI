"""Native assembly of the AeroForge variable-pitch demonstration components."""
import json
import math
from pathlib import Path
from uuid import uuid4

import adsk.core as core
import adsk.fusion as fusion


def link_pitch(root, radius_mm):
    """Link the native joints with the rack stroke to pitch-circle arc-length ratio."""
    joints = root.asBuiltJoints
    piston = joints.itemByName("Axial piston travel")
    angle = 3/radius_mm
    linked = []
    change = fusion.JointMotionTypes
    real = core.ValueInput.createByReal
    try:
        for name, rev in (("Right radial pitch",False),("Left radial pitch",True)):
            blade = joints.itemByName(name)
            spec = root.motionLinks.createInput(piston,blade)
            spec.motionOne = change.SliderJointSlideMotionType
            spec.motionTwo = change.RevoluteJointRotateMotionType
            spec.valueOne, spec.valueTwo = real(.3), real(angle)
            spec.isReversed = rev
            link = root.motionLinks.add(spec)
            link.name = "Piston to " + name.lower()
            linked.append(link)
    except Exception:
        for link in reversed(linked):
            link.deleteMe()
        raise


def assemble(directory):
    directory = Path(directory)
    manifest = json.loads((directory/"manifest.json").read_bytes())
    app = core.Application.get()
    app.documents.add(core.DocumentTypes.FusionDesignDocumentType)
    design = fusion.Design.cast(app.activeProduct)
    design.designType = fusion.DesignTypes.ParametricDesignType
    root = design.rootComponent
    root.attributes.add("AeroForge", "variable_pitch_source", manifest["source_design_id"])
    importer = app.importManager

    def occurrence(component, name):
        occ = component.occurrences.addNewComponent(core.Matrix3D.create())
        occ.component.name = name
        return occ

    fixed = occurrence(root, "Fixed aircraft interface")
    hub = occurrence(root, "Rotating hub")
    right = occurrence(root, "Right pitch trunnion")
    left = occurrence(root, "Left pitch trunnion")
    actuator = occurrence(root, "Axial pitch actuator")
    fixed.isGrounded = True
    groups = dict(fixed=fixed,hub=hub,right_blade=right,left_blade=left,actuator=actuator)
    temporary_brep = fusion.TemporaryBRepManager.get()
    for part in manifest["parts"]:
        component = groups[part["role"]].component
        count = component.bRepBodies.count
        child_count = component.occurrences.count
        nested_count = component.allOccurrences.count
        options = importer.createSTEPImportOptions(str(directory/f"{part['key']}.step"))
        if not importer.importToTarget(options, component):
            raise RuntimeError(f"Failed to import {part['key']}.")
        # STEP import can introduce floating sub-occurrences. Place their solids in
        # the driven component itself so the solver must move all its parts together.
        if component.occurrences.count > child_count:
            solids = []
            occurrences = component.allOccurrences
            for index in range(nested_count, occurrences.count):
                imported = occurrences.item(index)
                for proxy in imported.bRepBodies:
                    solid = temporary_brep.copy(proxy.nativeObject or proxy)
                    temporary_brep.transform(solid, imported.transform2)
                    solids.append(solid)
            for index in reversed(range(child_count, component.occurrences.count)):
                component.occurrences.item(index).deleteMe()
            feature = component.features.baseFeatures.add()
            feature.name = part["name"] + " geometry"
            feature.startEdit()
            for solid in solids:
                component.bRepBodies.add(solid, feature)
            feature.finishEdit()
        if component.bRepBodies.count <= count:
            raise RuntimeError(f"No rigidly placed solids for {part['key']}.")
        for index in range(count, component.bRepBodies.count):
            body = component.bRepBodies.item(index)
            body.name = part["name"]
            body.isLightBulbOn = part["key"] not in ("spinner","dome","barrel")
    geometry = fusion.JointGeometry.createByPoint(root.originConstructionPoint)
    directions = fusion.JointDirections

    def joint(name, base, moving, axis, slide=False):
        joints = root.asBuiltJoints
        definition = joints.createInput(base,moving,geometry)
        success = (definition.setAsSliderJointMotion(axis) if slide else
                   definition.setAsRevoluteJointMotion(axis))
        if not success:
            raise RuntimeError("Could not define " + name)
        result = joints.add(definition)
        result.name = name
        result.isLightBulbOn = False
        return result

    shaft = joint("Main shaft rotation",fixed,hub,directions.ZAxisJointDirection)
    right_joint = joint("Right radial pitch",hub,right,directions.XAxisJointDirection)
    left_joint = joint("Left radial pitch",hub,left,directions.XAxisJointDirection)
    piston_joint = joint("Axial piston travel",hub,actuator,directions.ZAxisJointDirection,slide=True)
    mr = fusion.RevoluteJointMotion.cast(right_joint.jointMotion)
    ml = fusion.RevoluteJointMotion.cast(left_joint.jointMotion)
    mp = fusion.SliderJointMotion.cast(piston_joint.jointMotion)
    radius_mm = manifest["gear_pitch_radius_mm"]
    angle_limit = 4/radius_mm
    for limit, maximum in ((mp.slideLimits,.4),(mr.rotationLimits,angle_limit),(ml.rotationLimits,angle_limit)):
        limit.minimumValue,limit.maximumValue = -maximum,maximum
        limit.isMinimumValueEnabled,limit.isMaximumValueEnabled = True,True
    link_pitch(root,radius_mm)
    assert_neutral(root)
    viewport = app.activeViewport
    viewport.fit()
    viewport.refresh()
    archive = directory/"variable-pitch-concept.f3d"
    staged_archive = directory/f"variable-pitch-{uuid4().hex}.f3d"
    exporter = design.exportManager
    if not exporter.execute(exporter.createFusionArchiveExportOptions(str(staged_archive),root)):
        raise RuntimeError("Fusion archive export failed.")
    staged_archive.replace(archive)
    viewport.saveAsImageFile(str(directory/"fusion-assembly-viewport.png"),1600,1000)
    for label in ("Hub barrel","Dome shell (piston cylinder)"):
        hub.component.bRepBodies.itemByName(label).isLightBulbOn = True
    viewport.refresh()
    viewport.saveAsImageFile(str(directory/"fusion-dome-exposed.png"),1600,1000)
    for label in ("Hub barrel","Dome shell (piston cylinder)"):
        hub.component.bRepBodies.itemByName(label).isLightBulbOn = False
    report = {
        "source_design_id": manifest["source_design_id"], "imported_components": len(manifest["parts"]),
        "verified_joints": [item.name for item in (shaft,right_joint,left_joint,piston_joint)],
        "neutral_pose_verified_before_export": True,
        "piston_and_crosshead_share_rigid_actuator_component": True,
        "piston_dome_interference_screen_mm": manifest["piston_dome_interference_screen_mm"],
        "rack_sector_and_dome_actuator_screen_mm": manifest["rack_sector_and_dome_actuator_screen_mm"],
        "gear_pitch_radius_mm": radius_mm,
        "coupling": "Both Fusion and Streamlit apply rack travel divided by the gear pitch radius.",
    }
    (directory/"fusion-verification.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    return report


def assert_neutral(root):
    """Reject displaced assemblies even when Fusion reports valid joint objects."""
    expected = list(core.Matrix3D.create().asArray())
    for occ in root.occurrences:
        displacement = max(abs(a-b) for a,b in zip(occ.transform2.asArray(),expected))
        if displacement > 1e-5:
            raise RuntimeError(f"Non-neutral occurrence {occ.name}: {displacement}")
    actuator = root.occurrences.itemByName("Axial pitch actuator:1")
    positions = {body.name: (body.boundingBox.minPoint.z,body.boundingBox.maxPoint.z)
                 for body in actuator.component.bRepBodies}
    rod = positions["Axial crosshead and rod"]
    piston = positions["Piston"]
    if abs(rod[1]-piston[0]) > .005:
        raise RuntimeError("Piston and crosshead geometry are separated at neutral.")


def verify_saved(directory):
    """Reopen the untouched export and compare actual body motion, not just joint values."""
    directory = Path(directory)
    app = core.Application.get()
    manager = app.importManager
    options = manager.createFusionArchiveImportOptions(str(directory/"variable-pitch-concept.f3d"))
    doc = manager.importToNewDocument(options)
    try:
        design = fusion.Design.cast(doc.products.itemByProductType("DesignProductType"))
        root = design.rootComponent
        assert_neutral(root)
        joints = root.asBuiltJoints
        slider = fusion.SliderJointMotion.cast(joints.itemByName("Axial piston travel").jointMotion)
        blade_motions = [fusion.RevoluteJointMotion.cast(joints.itemByName(name).jointMotion)
                         for name in ("Right radial pitch", "Left radial pitch")]
        actuator = joints.itemByName("Axial piston travel").occurrenceTwo
        hub = joints.itemByName("Main shaft rotation").occurrenceTwo
        names = ("Axial crosshead and rod", "Piston")

        def body_z():
            return [10*actuator.component.bRepBodies.itemByName(name)
                    .createForAssemblyContext(actuator).boundingBox.minPoint.z for name in names]

        before = body_z()
        dome = hub.component.bRepBodies.itemByName("Dome shell (piston cylinder)")
        if not dome or not dome.isSolid:
            raise RuntimeError("The dome shell solid was missing after reopening.")
        slider.slideValue = -.3
        app.activeViewport.refresh()
        displacement = [end-start for start,end in zip(before,body_z())]
        angles = [math.degrees(item.rotationValue) for item in blade_motions]
        if not all(abs(abs(travel)-3) < .02 for travel in displacement):
            raise RuntimeError(f"Unexpected physical piston/crosshead stroke: {displacement}")
        path = directory/"fusion-verification.json"
        report = json.loads(path.read_bytes())
        expected_pitch = math.degrees(3/report["gear_pitch_radius_mm"])
        if abs(displacement[0]-displacement[1]) > .01 or abs(sum(angles)) > .01 or abs(abs(angles[0])-expected_pitch) > .05:
            raise RuntimeError(f"Piston and pitch motion mismatch: {displacement}, {angles}")
        report.update(reopened_neutral_pose_verified=True, dome_shell_found=True,
                      verified_axial_body_travel_mm=displacement, verified_blade_joint_angles_deg=angles)
        path.write_text(json.dumps(report,indent=2),encoding="utf-8")
        return report
    finally:
        doc.close(False)
