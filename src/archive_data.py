"""Exact APC product joins to UIUC Volume 4 wind-tunnel runs."""
from collections import Counter
from pathlib import Path
import re

import numpy as np
import pandas as pd

from src.core import STATIONS, features

# Published Volume 4 release. The paper's table lists 16x6; the released files and index list 16x12.
PRODUCTS = {
    "12x6": (12, 6), "12x8": (12, 8), "12x10": (12, 10),
    "13x65": (13, 6.5), "13x8": (13, 8), "13x10": (13, 10),
    "14x7": (14, 7), "14x85": (14, 8.5), "14x10": (14, 10),
    "16x8": (16, 8), "16x10": (16, 10), "16x12": (16, 12),
    "18x8": (18, 8), "18x10": (18, 10), "18x12": (18, 12),
    "20x10": (20, 10), "21x13": (21, 13),
}
SOURCE_URL = "https://m-selig.ae.illinois.edu/props/volume-4/data/"
RUN = re.compile(r"apce_(\d+x\d+)_(?:[a-z\d]+_)?(\d{4,5})\.txt", re.I)


def manufacturer_geometry(path):
    lines = path.read_text(encoding="latin1").splitlines()
    table = next(i for i, line in enumerate(lines) if "CROSS-SECTION" in line)
    end = next(i for i, line in enumerate(lines[table:], table) if line.strip().startswith("RADIUS:"))
    if "(IN)" not in lines[table + 1] or "(DEG)" not in lines[table + 1]:
        raise ValueError(f"Unknown APC station units in {path.name}")
    data = np.array([[float(x) for x in line.split()] for line in lines[table + 2:end] if line.strip()])
    radius = float(lines[end].split()[1])
    blades = int(next(line.split()[1] for line in lines[end:] if line.strip().startswith("BLADES:")))
    if (data.shape[1] != 14 or not np.isfinite(data).all() or blades != 2
            or np.any(np.diff(data[:, 0]) <= 0) or not np.isclose(radius, data[-1, 0], atol=.0051, rtol=0)
            or np.any(data[:, 1] <= 0)):
        raise ValueError(f"Invalid geometry or blade count in {path.name}")
    radius = float(data[-1, 0])
    grid = STATIONS * radius
    columns = np.column_stack([np.interp(grid, data[:, 0], data[:, i]) for i in (1, 8, 7, 5, 6)])
    columns[:, [0, 3, 4]] /= radius
    names = [line.split() for line in lines if re.match(r"^\s*AIRFOIL[12]:", line)]
    if len(names) != 2 or [line[2] for line in names] != ["E63", "APC12"]:
        raise ValueError(f"Unverified airfoil sections in {path.name}")
    start, finish = (float(line[1].rstrip(",")) for line in names)
    if not 0 <= start < finish <= radius:
        raise ValueError(f"Invalid airfoil transition limits in {path.name}")
    blend = np.clip((grid - start) / (finish - start), 0, 1)
    return radius * 50.8, np.column_stack((STATIONS, columns[:, :3], blend))


def tunnel_rows(path, rpm):
    with path.open(encoding="utf-8-sig") as stream:
        first = stream.readline()
        embedded = re.fullmatch(r"RPM average\s*=\s*(\d+)\s*", first)
        first_sample = 2
        if embedded:
            if int(embedded[1]) != rpm:
                raise ValueError(f"RPM mismatch in {path.name}")
            first = stream.readline()
            first_sample += 1
        header = first.lower().replace("_", "").split()
        if header[:3] != ["j", "ct", "cp"]:
            raise ValueError(f"Unknown wind-tunnel schema in {path.name}: {header}")
        rows = np.loadtxt(stream, ndmin=2)
    if rows.shape[1] not in (3, 4) or not np.isfinite(rows).all():
        raise ValueError(f"Invalid wind-tunnel samples in {path.name}")
    return rows, first_sample


def load_thin_electric(raw):
    raw = Path(raw)
    archive = sorted((raw / "uiuc").glob("**/volume-4/data"))
    # Direct official run downloads are supported explicitly when the complete ZIP is unavailable.
    folder = archive[0] if len(archive) == 1 else raw / "uiuc-volume-4"
    paths = sorted(folder.glob("*.txt"))
    geometry_files = {path.stem.upper(): path for path in (raw / "apc").rglob("*.PE0")}
    geometry = {}
    rows = []
    exclusions = Counter()
    for path in paths:
        match = RUN.fullmatch(path.name)
        if not match or match[1] not in PRODUCTS:
            exclusions["outside_forward_thin_electric_schema"] += 1
            continue
        product = match[1]
        _, pitch = PRODUCTS[product]
        apc = geometry_files.get(f"{product}E-PERF".upper())
        if not apc:
            exclusions["no_exact_apc_product"] += 1
            continue
        if product not in geometry:
            diameter, shape = manufacturer_geometry(apc)
            geometry[product] = diameter, pitch / (diameter / 25.4), shape
        diameter, pitch_ratio, shape = geometry[product]
        rpm = int(match[2])
        samples, first_sample = tunnel_rows(path, rpm)
        for row_number, (j, ct, cp, *_) in enumerate(samples, start=first_sample):
            if j < 0 or cp <= 0:
                exclusions["outside_positive_power_forward_regime"] += 1
                continue
            rows.append(dict(
                propeller=product, family="APC Thin Electric", volume=4, blades=2,
                source=path.name, source_url=SOURCE_URL + path.name, source_line=row_number,
                geometry_source=apc.relative_to(raw / "apc").as_posix(),
                diameter_basis="APC design radius proxy; UIUC test diameter unverified",
                **features(diameter, pitch_ratio, shape, rpm, j), CT=ct, CP=cp,
            ))
    frame = pd.DataFrame(rows)
    if frame.empty or frame.propeller.nunique() < 4:
        raise ValueError("At least four exact Thin Electric matches are needed; acquire official records.")
    audit = {
        "volume_4_input": "complete UIUC archive" if len(archive) == 1 else "official Volume 4 run downloads",
        "volume_4_text_files": len(paths), "matched_products": sorted(geometry),
        "matches": len(geometry), "runs": int(frame.source.nunique()), "observations": len(frame),
        "exclusions": dict(exclusions),
        "geometry_identity": "exact product code; current manufacturer geometry proxy",
        "acceptance_blocker": "UIUC specimen true diameters and airfoil geometry remain unverified",
    }
    return frame, geometry, audit


def inventory_volumes(raw):
    """List available archive files and the first nonempty line of each text schema."""
    result = {}
    for volume in sorted((Path(raw) / "uiuc").glob("**/volume-[1-4]")):
        counts = Counter()
        headers = Counter()
        for path in volume.rglob("*"):
            if path.is_file():
                counts[path.suffix.lower()] += 1
                if path.suffix.lower() == ".txt":
                    with path.open(encoding="latin1") as stream:
                        header = next((line.strip() for line in stream if line.strip()), "")
                    if len(header) < 100 and not header[:1].isdigit():
                        headers[" ".join(header.split())] += 1
        result[volume.name] = {"extensions": dict(counts), "text_headers": dict(headers.most_common(15))}
    return result

