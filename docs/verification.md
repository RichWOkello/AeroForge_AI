# Verification record

The archive study and Fusion reconstruction refer to design `2012606d8abd`. This document records how the artifacts were matched and which checks can be repeated.

## Data and models

- UIUC archive publisher MD5 `a41e484f1fd0fb6ff80b76e27410808b`. The verified ZIP contained 3,652 files.
- APC February 2026 geometry archive SHA-256 `85a97375dd9ffaeb38022cef1b5d79ac86c56f2960e9917369ad0e55ce37df38`. The official download contained 453 files.
- Training input SHA-256 `94b90f2161e17058ef924a4d72daedfabee64efc76b1259b71073deb70f5871f`.
- Volume 4 contributes 128 wind-tunnel runs. Static sweeps are separate and excluded from the forward-flight training. One forward run includes an embedded mean RPM and was parsed with filename agreement checked.
- The selected Extra Trees model uses a minimum of six observations per leaf. Nine withheld Thin Electric design groups produce a 90% split-conformal archival lower-CT and upper-CP screen. Model fitting and selection exclude these nine groups. Coverage of the adaptively selected 345 mm geometry is unknown.

## Geometry

- Both CAD engines consumed section payload SHA-256 `d57ba53b52f5e25f57a5ac1716bcb1fe8c2c62d6b579192e2c745b1439d5fb44`.
- OpenCascade validated one solid. The STEP reimport and STL each measured a span of 345.0 mm. The exported mesh is watertight and consistently wound.
- Fusion executed a native, one-body timeline with a measured 345.0 mm span. Its body volume is 64,200.9 mm³. The OpenCascade volume is 64,222.5 mm³. The two spline loft kernels produced a volume difference of approximately 0.034%.
- The exported F3D was reopened in Fusion. In the reopened copy, increasing the bore diameter reduced the solid volume by 81.5 mm³. Restoring the parameter returned the solid to its original volume.
- The two Fusion studio images were completed by the local Autodesk Fusion renderer at 1,920 × 1,080. The separately named viewport image is a view capture.
- The CAD hub and bore are concept dimensions. The hub-to-blade junction needs a radius and a structural review before manufacturing.

## Review gates

Analytic aerodynamic induction, blade stress and motor PID traces are simulation outputs. A material specification, calibrated airfoil polars, independent aero and structural verification, a machine and fixture model, and a powered test plan are outstanding. Manufacturing visualization illustrates stock and setup orientations. Toolpaths and manufacturing release depend on those inputs.
