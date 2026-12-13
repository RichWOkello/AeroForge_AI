"""Physics screens and a closed-loop motor simulation for concept studies."""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.integrate import trapezoid


def aerodynamic_screen(design, sections, rho=1.225, viscosity=1.81e-5, *,
                       zero_lift_deg=-2., profile_drag=.018):
    """Blade element estimate with uniform induced flow and assumed section polars."""
    radius = design["diameter_mm"] / 2000
    omega = design["rpm"] * np.pi / 30
    speed = design["air_speed_m_s"]
    blade_count = design["blades"]
    hub_fraction = design["hub_radius_mm"] / (radius * 1000)
    first_exposed = max(sections.r_over_R.iloc[0], hub_fraction)
    if not 0 <= first_exposed < 1:
        raise ValueError("A blade section must extend beyond the hub.")
    edges = np.linspace(first_exposed, 1, 81)
    radial = (edges[:-1] + edges[1:]) * radius / 2
    dr = np.diff(edges) * radius
    chord = np.interp(radial/radius, sections.r_over_R, sections.chord_over_R) * radius
    twist = np.deg2rad(np.interp(radial/radius, sections.r_over_R, sections.twist_deg))
    induced = 0.0
    for iteration in range(150):
        phi = np.arctan2(speed + induced, omega * radial)
        relative = np.hypot(speed + induced, omega * radial)
        alpha = twist - phi
        cl = np.clip(2*np.pi*(alpha - np.deg2rad(zero_lift_deg)), -1.1, 1.1)
        cd = profile_drag + .025*cl**2
        pressure = .5*rho*relative**2 * chord
        axial = pressure*(cl*np.cos(phi) - cd*np.sin(phi))
        tangential = pressure*(cl*np.sin(phi) + cd*np.cos(phi))
        thrust = float(blade_count*np.sum(axial*dr))
        torque = float(blade_count*np.sum(tangential*radial*dr))
        target = (np.sqrt(speed**2 + 2*max(thrust, 0)/(rho*np.pi*radius**2)) - speed)/2
        if abs(target-induced) < 1e-5:
            break
        induced += .15*(target - induced)
    return {
        "thrust_N": thrust, "torque_Nm": torque, "shaft_power_W": torque*omega,
        "induced_velocity_m_s": induced, "tip_mach_assumed": np.hypot(omega*radius, speed+induced)/343,
        "root_cutoff_r_over_R": float(first_exposed),
        "converged": bool(iteration < 149), "clipped_polar_fraction": float(np.mean(np.abs(cl) >= 1.1)),
        "method": "Blade element estimate with uniform actuator-disk induction and assumed lift/drag polars.",
    }, pd.DataFrame({"radius_m": radial, "chord_m": chord, "reynolds": rho*relative*chord/viscosity,
                      "angle_of_attack_deg": np.rad2deg(alpha), "axial_load_N_m_per_blade": axial})


def structural_screen(design, profiles, aero, density):
    """Section-based centrifugal and bending estimates for one blade."""
    points = np.asarray(profiles, dtype=float) / 1000
    radial = points[:, 0, 0]
    yz = points[:, :, 1:]
    y, z = yz.transpose(2, 0, 1)
    y1, z1 = np.roll(y, -1, axis=1), np.roll(z, -1, axis=1)
    cross = y*z1 - y1*z
    area_signed = cross.sum(axis=1)/2
    area = np.abs(area_signed)
    centroid = ((z+z1)*cross).sum(axis=1)/(6*area_signed)
    inertia = np.abs(((z*z+z*z1+z1*z1)*cross).sum(axis=1)/12) - area*centroid**2
    hub = design["hub_radius_mm"]/1000
    if hub >= radial[-1] or density <= 0 or np.any(inertia <= 0) or np.any(area <= 0):
        raise ValueError("Positive density and nondegenerate outboard sections are required.")
    span = np.unique(np.r_[hub, radial[radial > hub]])
    section_area = np.interp(span, radial, area)
    inertia_at_hub = np.interp(hub, radial, inertia)
    extreme = np.interp(hub, radial, np.abs(z-centroid[:, None]).max(axis=1))
    omega = design["rpm"] * np.pi/30
    centrifugal = density*omega**2*trapezoid(section_area*span, span)
    load = np.interp(span, aero.radius_m, aero.axial_load_N_m_per_blade)
    moment = abs(trapezoid(load*(span-hub), span))
    return {
        "assumed_density_kg_m3": density, "outboard_mass_per_blade_g": 1000*density*trapezoid(section_area, span),
        "centrifugal_force_N": centrifugal, "axial_bending_moment_Nm": moment,
        "nominal_combined_stress_MPa": (centrifugal/section_area[0] + moment*extreme/inertia_at_hub)/1e6,
        "method": "Section polygon properties and cantilever loads. Hub stress concentration, material allowables, fatigue and modal response require separate verification.",
    }


@dataclass(frozen=True)
class Motor:
    resistance_ohm: float = .16
    inductance_H: float = .00035
    torque_constant_Nm_A: float = .035
    inertia_kg_m2: float = .00025
    damping_Nm_s: float = .000015
    supply_V: float = 32
    current_limit_A: float = 25


def simulate_motor(motor, target_rpm, gains, design_torque, design_rpm, disturbance=.25):
    """Average DC-equivalent motor with back EMF, quadratic load and clamped PID."""
    if min(target_rpm, design_rpm, motor.resistance_ohm, motor.inductance_H,
           motor.inertia_kg_m2, motor.supply_V, motor.current_limit_A) <= 0 or min(gains) < 0:
        raise ValueError("Use positive motor constants and nonnegative PID gains.")
    kp, ki, kd = gains
    dt = .001
    time = np.arange(0, 4+dt/2, dt)
    target = target_rpm*np.pi/30
    load_constant = max(design_torque, 0)/(design_rpm*np.pi/30)**2
    omega = current = integral = derivative = 0.0
    decay = np.exp(-motor.resistance_ohm*dt/motor.inductance_H)
    rows = []
    for step, t in enumerate(time):
        error = target-omega
        raw_voltage = kp*error + ki*integral - kd*derivative
        voltage = float(np.clip(raw_voltage, 0, motor.supply_V))
        if (0 < raw_voltage < motor.supply_V or
                (raw_voltage >= motor.supply_V and error < 0) or (raw_voltage <= 0 and error > 0)):
            integral += error*dt
        equilibrium = (voltage-motor.torque_constant_Nm_A*omega)/motor.resistance_ohm
        current = float(np.clip(equilibrium+(current-equilibrium)*decay, 0, motor.current_limit_A))
        load = load_constant*omega**2*((1+disturbance) if t >= 2 else 1)
        speed_change = (motor.torque_constant_Nm_A*current-load-motor.damping_Nm_s*omega)/motor.inertia_kg_m2
        derivative += .1*(speed_change-derivative)
        omega = max(0, omega+speed_change*dt)
        if step % 10 == 0:
            rows.append((t, omega*30/np.pi, target_rpm, voltage, current, load))
    return pd.DataFrame(rows, columns=["Time (s)", "Speed (RPM)", "Target (RPM)",
                                      "Voltage (V)", "Current (A)", "Load torque (N m)"])


def manufacturing_screen(cad, design, stock_allowance_mm):
    dimensions = np.asarray(cad["bounding_box_mm"])
    return {
        "design_id": design["design_id"],
        "concept_stock_envelope_mm": (dimensions + 2*stock_allowance_mm).tolist(),
        "geometry_gate": bool(cad["solid_valid"] and cad["mesh_watertight"] and cad["solid_count"] == 1),
        "fixtures_verified": False, "machine_verified": False, "tool_access_verified": False,
        "process": [
            "Inspect material stock and define bore datum and rotation axis.",
            "Prove fixturing and keep supporting stock around both blades.",
            "Simulate both setup orientations for tool, holder and fixture clearance.",
            "Inspect chord, twist, tip thickness, bore concentricity and static balance.",
            "Obtain independent aerodynamic and structural review before powered testing.",
        ],
    }
