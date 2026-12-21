#!/usr/bin/env python3
"""Generate parity fixtures: run the original Python Flask /api/analyze on real SOHO sample
frames (simulating the old frontend's 512px JPEG base64 upload), and save the decoded 512x512
grayscale arrays + Python results so the JS engine can be compared bit-for-bit (to rounding)."""
import base64
import io
import json
import os
import sys

import numpy as np
from PIL import Image

SITE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(SITE, "tests", "fixtures")
os.makedirs(FIX, exist_ok=True)

APP_DIR = "/workspace/mini-apps/soho-comet-ai"
sys.path.insert(0, APP_DIR)
os.chdir("/workspace")  # so relative model fallbacks resolve
import app as soho_app  # noqa: E402

SAMPLE = {
    "C2": [
        "/workspace/downloads/soho/c2_frames/f_001.png",
        "/workspace/downloads/soho/c2_frames/f_002.png",
        "/workspace/downloads/soho/c2_frames/f_003.png",
    ],
    "C3": [
        "/workspace/downloads/soho/c3_frames/f_001.png",
        "/workspace/downloads/soho/c3_frames/f_002.png",
        "/workspace/downloads/soho/c3_frames/f_003.png",
    ],
}

# extra scenario: 3 frames a bit farther apart in the C2 stack (f_001, f_005, f_009)
EXTRA = {
    "C2_span": ("C2", [
        "/workspace/downloads/soho/c2_frames/f_001.png",
        "/workspace/downloads/soho/c2_frames/f_005.png",
        "/workspace/downloads/soho/c2_frames/f_009.png",
    ]),
    "C3_span": ("C3", [
        "/workspace/downloads/soho/c3_frames/f_001.png",
        "/workspace/downloads/soho/c3_frames/f_005.png",
        "/workspace/downloads/soho/c3_frames/f_009.png",
    ]),
}

# v13: real archive triplets for the newly added cameras (orig_size = frame width, gap_min = real spacing)
V13 = "/workspace/downloads/soho/v13"
V13_SCENARIOS = {
    "CCOR1": ("CCOR1", [
        f"{V13}/20261215_1015_ccor1_1024by960.jpg",
        f"{V13}/20261215_1030_ccor1_1024by960.jpg",
        f"{V13}/20261215_1045_ccor1_1024by960.jpg",
    ], 1204, 15.0),
    "CCOR2": ("CCOR2", [
        f"{V13}/20261217_1100_ccor2_1024by960.jpg",
        f"{V13}/20261217_1115_ccor2_1024by960.jpg",
        f"{V13}/20261217_1130_ccor2_1024by960.jpg",
    ], 1204, 15.0),
    "COR2A": ("COR2A", [
        f"{V13}/20261218_232330_dbc2A.png",
        f"{V13}/20261218_233830_dbc2A.png",
        f"{V13}/20261218_235330_dbc2A.png",
    ], 1024, 15.0),
    "HI1A": ("HI1A", [
        f"{V13}/20261218_220831_tbh1A.png",
        f"{V13}/20261218_224831_tbh1A.png",
        f"{V13}/20261218_232831_tbh1A.png",
    ], 1024, 40.0),
}


def frontend_b64(path):
    """Mimic browser: draw into 512x512 canvas, toDataURL('image/jpeg', 0.78)."""
    im = Image.open(path).convert("RGB")
    im = im.resize((512, 512), Image.BILINEAR)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=78)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def server_decode_gray(b64):
    """Exactly what app.py does after receiving the base64 upload."""
    if "," in b64:
        b64 = b64.split(",", 1)[1]
    raw = base64.b64decode(b64)
    im = Image.open(io.BytesIO(raw)).convert("L")
    if im.size != (512, 512):
        im = im.resize((512, 512), Image.BILINEAR)
    return np.array(im, dtype=np.float32)


client = soho_app.app.test_client()
manifest = []

scenarios = [("C2", "C2", SAMPLE["C2"]), ("C3", "C3", SAMPLE["C3"])]
for name, (cam, paths) in EXTRA.items():
    scenarios.append((name, cam, paths))
for name, (cam, paths, orig, gap) in V13_SCENARIOS.items():
    if all(os.path.exists(p) for p in paths):
        scenarios.append((name, cam, paths))


def add_blob(arr, cx, cy, amp, sx, sy, ang):
    """Add a rotated 2D Gaussian (in 1024 px space) to a float image array."""
    H, W = arr.shape
    yy, xx = np.mgrid[0:H, 0:W]
    dx = xx - cx
    dy = yy - cy
    ca, sa = np.cos(ang), np.sin(ang)
    u = dx * ca + dy * sa
    v = -dx * sa + dy * ca
    arr += amp * np.exp(-0.5 * ((u / sx) ** 2 + (v / sy) ** 2))


def make_synthetic(name, camera, base_path, stops_512, speed_amp, tail_amp):
    """Create 3 frames with a synthetic straight-moving comet toward the Sun (and a slow +X star)."""
    base = np.array(Image.open(base_path).convert("L"), dtype=np.float64)
    # clean the frame to avoid interference: use a smooth low-contrast version as background
    base = base * 0.25 + 30.0
    paths = []
    pts = stops_512
    direction = np.array(pts[-1]) - np.array(pts[0])
    direction = direction / (np.linalg.norm(direction) + 1e-9)
    for i, (x512, y512) in enumerate(pts):
        frame = base.copy()
        # comet head (1024 space = 2x)
        add_blob(frame, x512 * 2.0, y512 * 2.0, speed_amp, 2.6, 2.6, 0.0)
        # faint tail trailing behind the motion (away from the Sun)
        bx = (x512 - direction[0] * 4.5) * 2.0
        by = (y512 - direction[1] * 4.5) * 2.0
        ang = np.arctan2(direction[1], direction[0])
        add_blob(frame, bx, by, tail_amp, 9.0, 1.8, ang)
        # background star drifting +X (3 px per frame in 512 space -> C2 30 px/h)
        add_blob(frame, (100.0 + 3.0 * i) * 2.0, 150.0 * 2.0, 90.0, 2.2, 2.2, 0.0)
        frame = np.clip(frame, 0, 255).astype(np.uint8)
        p = os.path.join(FIX, f"synthetic_{name}_f{i}.png")
        Image.fromarray(frame, mode="L").convert("RGB").save(p)
        paths.append(p)
    return paths


if "--synthetic" in sys.argv or True:
    # C2: step 6 px/frame (speed 60 px/h), heading toward the Sun (center 256,256)
    p0 = (345.0, 420.0)
    dirv = np.array([256.0, 256.0]) - np.array(p0)
    dirv = dirv / np.linalg.norm(dirv)
    stops_c2 = [(p0[0] + dirv[0] * 6.0 * i, p0[1] + dirv[1] * 6.0 * i) for i in range(3)]
    syn_c2 = make_synthetic("C2", "C2", SAMPLE["C2"][0], stops_c2, 130.0, 45.0)
    # C3: step 2 px/frame (speed 20 px/h)
    p1 = (315.0, 330.0)
    dirv3 = np.array([256.0, 256.0]) - np.array(p1)
    dirv3 = dirv3 / np.linalg.norm(dirv3)
    stops_c3 = [(p1[0] + dirv3[0] * 1.0 * i, p1[1] + dirv3[1] * 1.0 * i) for i in range(3)]
    syn_c3 = make_synthetic("C3", "C3", SAMPLE["C3"][0], stops_c3, 130.0, 45.0)
    scenarios.append(("C2_synthetic", "C2", syn_c2))
    scenarios.append(("C3_synthetic", "C3", syn_c3))

for name, cam, paths in scenarios:
    images = [frontend_b64(p) for p in paths]
    if name in V13_SCENARIOS:
        orig_size = V13_SCENARIOS[name][2]
        gap_min = V13_SCENARIOS[name][3]
    else:
        orig_size = 1024  # source PNGs are 1024x1024 -> frontend sets origSize=1024
        gap_min = None
    payload = {"images": images, "camera": cam, "orig_size": orig_size}
    if gap_min is not None:
        payload["gap_min"] = gap_min
    resp = client.post("/api/analyze", json=payload)
    assert resp.status_code == 200, (name, resp.status_code, resp.get_data(as_text=True)[:500])
    result = resp.get_json()
    grays = []
    for i, b64 in enumerate(images):
        g = server_decode_gray(b64)
        fname = f"{name}_f{i}.f32"
        g.astype("<f4").tofile(os.path.join(FIX, fname))
        grays.append(fname)
    with open(os.path.join(FIX, f"{name}_python_result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    manifest.append({
        "name": name, "camera": cam, "orig_size": orig_size, "gap_min": gap_min,
        "sources": paths, "gray_files": grays,
        "python_result": f"{name}_python_result.json",
    })
    print(f"[{name}] candidates={len(result['candidates'])} weak={result['weak_count']} "
          f"bg_stars={len(result['bg_stars'])} rej_speed={result['rejected_speed_count']} "
          f"thresholds={result['peak_thresholds']}")

with open(os.path.join(FIX, "manifest.json"), "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=1)
print("fixtures written to", FIX)
