"""Generate a spec-compliant glTF 2.0 (.glb) Female Android Head with PBR textures & morph targets."""

from __future__ import annotations

import io
import json
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _pad4(data: bytes, fill: bytes = b"\x00") -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + fill * (4 - rem)


def build_pbr_textures(size: int = 512) -> tuple[bytes, bytes, bytes, bytes]:
    """Build 512x512 baseColor, normal, metallicRoughness, and emissive PNGs mapped to (u, v)."""
    # UV convention: u in [0,1] wraps horizontally (u=0.5 is front center +Z), v in [0,1] top-to-bottom
    base = Image.new("RGBA", (size, size), (236, 235, 246, 255))
    draw = ImageDraw.Draw(base)

    # Heightfield for normal map & roughness/metallic map
    height = np.zeros((size, size), dtype=np.float32)
    rough = np.full((size, size), int(0.34 * 255), dtype=np.uint8)
    metal = np.full((size, size), int(0.06 * 255), dtype=np.uint8)
    emissive = Image.new("RGBA", (size, size), (0, 0, 0, 255))
    edraw = ImageDraw.Draw(emissive)

    cx = size // 2

    # Helmet upper shell (v < 0.34 -> metallic pearlescent silver-white)
    helmet_h = int(size * 0.33)
    draw.rectangle([0, 0, size, helmet_h], fill=(242, 246, 252, 255))
    rough[:helmet_h, :] = int(0.16 * 255)
    metal[:helmet_h, :] = int(0.62 * 255)
    height[:helmet_h, :] += 0.25

    # Back of head armor (u < 0.26 or u > 0.74)
    side_x0 = int(size * 0.27)
    side_x1 = int(size * 0.73)
    draw.rectangle([0, 0, side_x0, size], fill=(230, 236, 246, 255))
    draw.rectangle([side_x1, 0, size, size], fill=(230, 236, 246, 255))
    rough[:, :side_x0] = int(0.18 * 255)
    rough[:, side_x1:] = int(0.18 * 255)
    metal[:, :side_x0] = int(0.65 * 255)
    metal[:, side_x1:] = int(0.65 * 255)

    # Top crown violet stripe
    draw.rectangle([cx - 18, 0, cx + 18, int(size * 0.16)], fill=(109, 40, 217, 255))

    # Central Forehead Violet Shield (u~0.5, v in [0.16, 0.33])
    shield_pts = [
        (cx - 26, int(size * 0.17)),
        (cx + 26, int(size * 0.17)),
        (cx + 20, int(size * 0.30)),
        (cx, int(size * 0.34)),
        (cx - 20, int(size * 0.30)),
    ]
    draw.polygon(shield_pts, fill=(109, 40, 217, 255), outline=(15, 23, 42, 255))
    # Cyan V-tip at bottom of forehead shield
    vtip_pts = [
        (cx - 12, int(size * 0.31)),
        (cx + 12, int(size * 0.31)),
        (cx, int(size * 0.355)),
    ]
    draw.polygon(vtip_pts, fill=(0, 229, 255, 255))
    edraw.polygon(vtip_pts, fill=(0, 229, 255, 255))

    # V-shaped brow seam separating helmet from face
    seam_pts = [
        (side_x0, int(size * 0.28)),
        (cx - 22, int(size * 0.32)),
        (cx, int(size * 0.355)),
        (cx + 22, int(size * 0.32)),
        (side_x1, int(size * 0.28)),
    ]
    draw.line(seam_pts, fill=(20, 28, 45, 255), width=3)

    # Symmetrical Side Temple Violet Armor Panels + Cyan Edge Slits
    for s in (-1, 1):
        tx = cx + s * int(size * 0.145)
        t_pts = [
            (tx - s * 22, int(size * 0.18)),
            (tx + s * 24, int(size * 0.20)),
            (tx + s * 28, int(size * 0.31)),
            (tx - s * 16, int(size * 0.29)),
        ]
        draw.polygon(t_pts, fill=(109, 40, 217, 255), outline=(15, 23, 42, 255))
        slit = [(tx - s * 14, int(size * 0.305)), (tx + s * 22, int(size * 0.32))]
        draw.line(slit, fill=(0, 229, 255, 255), width=3)
        edraw.line(slit, fill=(0, 229, 255, 255), width=3)

        # Soft arched eyebrows (v~0.39)
        bx = cx + s * int(size * 0.068)
        by = int(size * 0.395)
        draw.arc([bx - 24, by - 8, bx + 24, by + 12], start=195 if s < 0 else 185, end=345 if s < 0 else 355, fill=(72, 68, 96, 255), width=4)

        # Subtle dark eyeliner above eye socket (v~0.445)
        ex = cx + s * int(size * 0.068)
        ey = int(size * 0.445)
        draw.arc([ex - 20, ey - 10, ex + 20, ey + 10], start=185, end=355, fill=(18, 22, 38, 255), width=4)

        # Cheek-temple violet armor plate & robotic cheek/chin seam (v~0.56..0.72)
        ckx = cx + s * int(size * 0.135)
        c_pts = [
            (ckx - s * 14, int(size * 0.54)),
            (ckx + s * 18, int(size * 0.56)),
            (ckx + s * 14, int(size * 0.65)),
            (ckx - s * 10, int(size * 0.62)),
        ]
        draw.polygon(c_pts, fill=(124, 58, 237, 255), outline=(30, 41, 59, 255))
        draw.line([(ckx - s * 22, int(size * 0.52)), (ckx + s * 20, int(size * 0.55))], fill=(30, 41, 59, 255), width=2)
        # Chin seam lines
        draw.line(
            [(cx + s * 18, int(size * 0.72)), (cx + s * 36, int(size * 0.66))],
            fill=(51, 65, 85, 255),
            width=2,
        )

    # Soft pearlescent-lavender lips (u~0.5, v~0.64)
    ly = int(size * 0.645)
    draw.polygon(
        [(cx - 22, ly), (cx - 8, ly - 5), (cx, ly - 3), (cx + 8, ly - 5), (cx + 22, ly), (cx, ly + 4)],
        fill=(182, 165, 218, 255),
    )
    draw.polygon(
        [(cx - 20, ly + 1), (cx + 20, ly + 1), (cx + 10, ly + 8), (cx - 10, ly + 8)],
        fill=(168, 148, 206, 255),
    )
    draw.line([(cx - 22, ly), (cx + 22, ly)], fill=(45, 38, 68, 255), width=2)

    # Mechanical neck rib glow (v > 0.80)
    neck_y = int(size * 0.80)
    draw.rectangle([0, neck_y, size, size], fill=(22, 26, 42, 255))
    rough[neck_y:, :] = int(0.28 * 255)
    metal[neck_y:, :] = int(0.75 * 255)
    draw.rectangle([cx - 6, neck_y + 12, cx + 6, size - 10], fill=(139, 92, 246, 255))
    edraw.rectangle([cx - 4, neck_y + 14, cx + 4, size - 12], fill=(139, 92, 246, 255))

    # Build Normal Map from luminance/seam height gradients
    gray = np.asarray(base.convert("L"), dtype=np.float32) / 255.0
    hmap = height + (1.0 - gray) * 0.12
    gy, gx = np.gradient(hmap * 4.0)
    nx = -gx
    ny = -gy
    nz = np.ones_like(nx)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
    n_rgb = np.stack(
        [
            ((nx / norm) * 0.5 + 0.5) * 255.0,
            ((ny / norm) * 0.5 + 0.5) * 255.0,
            ((nz / norm) * 0.5 + 0.5) * 255.0,
        ],
        axis=-1,
    ).astype(np.uint8)
    normal_img = Image.fromarray(n_rgb, mode="RGB").filter(ImageFilter.GaussianBlur(radius=0.4))

    # glTF metallicRoughnessTexture: G = roughness, B = metallic
    mr_rgb = np.stack([np.zeros_like(rough), rough, metal], axis=-1)
    mr_img = Image.fromarray(mr_rgb, mode="RGB")

    return _png_bytes(base), _png_bytes(normal_img), _png_bytes(mr_img), _png_bytes(emissive)


def build_eye_texture(size: int = 256) -> tuple[bytes, bytes]:
    """Build luminous electric-blue/cyan iris + dark pupil + white sclera texture."""
    img = Image.new("RGBA", (size, size), (242, 244, 252, 255))
    emissive = Image.new("RGBA", (size, size), (0, 0, 0, 255))
    draw = ImageDraw.Draw(img)
    edraw = ImageDraw.Draw(emissive)

    cx = size // 2
    cy = size // 2
    # Outer dark limbal ring
    r_iris = int(size * 0.22)
    draw.ellipse([cx - r_iris - 3, cy - r_iris - 3, cx + r_iris + 3, cy + r_iris + 3], fill=(12, 34, 68, 255))
    # Electric blue -> cyan gradient iris
    for r in range(r_iris, 8, -2):
        t = 1.0 - (r / r_iris)
        col = (int(0 + t * 56), int(165 + t * 85), 255, 255)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
        edraw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(col[0], col[1], 255, 255))

    # Dark pupil + crisp specular catchlight
    r_pup = int(size * 0.085)
    draw.ellipse([cx - r_pup, cy - r_pup, cx + r_pup, cy + r_pup], fill=(6, 10, 22, 255))
    edraw.ellipse([cx - r_pup, cy - r_pup, cx + r_pup, cy + r_pup], fill=(0, 0, 0, 255))
    draw.ellipse([cx + 10, cy - 16, cx + 18, cy - 8], fill=(255, 255, 255, 255))

    return _png_bytes(img), _png_bytes(emissive)


def generate_sculpted_head_mesh(
    nu: int = 96, nv: int = 72
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """Generate a continuous 96x72 sculpted female android head with 8 morph targets."""
    u = np.linspace(0.0, 1.0, nu, dtype=np.float32)
    v = np.linspace(0.02, 0.98, nv, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    # phi=0 at u=0.5 (+Z front center), theta from 0 (top) to pi (bottom)
    phi = (uu - 0.5) * (2.0 * math.pi)
    theta = vv * math.pi

    sin_t = np.sin(theta)
    cos_t = np.cos(theta)
    sin_p = np.sin(phi)
    cos_p = np.cos(phi)

    x = sin_t * sin_p * 0.72
    y = cos_t * 0.98
    z = sin_t * cos_p * 0.80

    front = np.clip(cos_p, 0.0, 1.0)
    # Feminine V-line jaw taper below cheekbones
    jaw_t = np.clip((-0.08 - y) / 0.76, 0.0, 1.0) * (0.4 + 0.6 * front)
    x *= 1.0 - jaw_t * 0.34
    z *= 1.0 - jaw_t * 0.16

    # Neck taper at bottom (v > 0.78)
    neck_t = np.clip((vv - 0.78) / 0.20, 0.0, 1.0)
    x *= 1.0 - neck_t * 0.62
    z *= 1.0 - neck_t * 0.64
    y -= neck_t * 0.22

    # Anatomical facial landmarks on front surface
    # Cheekbones
    cheek = np.exp(-(((np.abs(x) - 0.29) / 0.15) ** 2 + ((y + 0.04) / 0.13) ** 2))
    z += cheek * 0.085 * front
    # Orbital eye sockets (recessed so eyeballs sit naturally inside)
    eye_sock = np.exp(-(((np.abs(x) - 0.23) / 0.12) ** 2 + ((y - 0.11) / 0.085) ** 2))
    z -= eye_sock * 0.125 * front
    # Refined nose bridge & tip
    nose_b = np.exp(-((x / 0.055) ** 2 + ((y - 0.01) / 0.16) ** 2))
    nose_t = np.exp(-((x / 0.048) ** 2 + ((y + 0.14) / 0.055) ** 2))
    z += (nose_b * 0.115 + nose_t * 0.075) * front
    # Delicate chin
    chin = np.exp(-((x / 0.14) ** 2 + ((y + 0.64) / 0.12) ** 2))
    z += chin * 0.075 * front
    # Upper & lower lip ridge
    upper_lip = np.exp(-((x / 0.14) ** 2 + ((y + 0.35) / 0.032) ** 2))
    lower_lip = np.exp(-((x / 0.12) ** 2 + ((y + 0.41) / 0.036) ** 2))
    mouth_seam = np.exp(-((x / 0.15) ** 2 + ((y + 0.38) / 0.014) ** 2))
    z += (upper_lip * 0.042 + lower_lip * 0.044 - mouth_seam * 0.025) * front

    pos = np.stack([x, y, z], axis=-1).reshape(-1, 3).astype(np.float32)
    uv = np.stack([uu, vv], axis=-1).reshape(-1, 2).astype(np.float32)

    # Triangle indices
    idx = []
    for j in range(nv - 1):
        for i in range(nu - 1):
            a = j * nu + i
            b = a + 1
            c = (j + 1) * nu + i
            d = c + 1
            idx.extend([a, c, b, b, c, d])
    indices = np.array(idx, dtype=np.uint32)

    # Compute smooth vertex normals
    normals = np.zeros_like(pos)
    tris = indices.reshape(-1, 3)
    v0 = pos[tris[:, 0]]
    v1 = pos[tris[:, 1]]
    v2 = pos[tris[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    for k in range(3):
        np.add.at(normals, tris[:, k], fn)
    n_len = np.linalg.norm(normals, axis=1, keepdims=True) + 1e-8
    normals = (normals / n_len).astype(np.float32)

    # Build 8 Morph Targets (delta positions)
    px = pos[:, 0]
    py = pos[:, 1]
    pz = pos[:, 2]
    f_mask = np.clip(pz / 0.65, 0.0, 1.0)

    # 1. jawOpen: drops lower jaw, chin, and lower lip smoothly
    jaw_mask = np.clip((-0.38 - py) / 0.25, 0.0, 1.0) * np.clip(1.0 - np.clip((uv[:, 1] - 0.78) / 0.10, 0.0, 1.0), 0.0, 1.0) * f_mask
    d_jaw = np.zeros_like(pos)
    d_jaw[:, 1] = -0.11 * jaw_mask
    d_jaw[:, 2] = -0.025 * jaw_mask

    # 2. mouthWide
    corner_mask = np.exp(-(((np.abs(px) - 0.14) / 0.09) ** 2 + ((py + 0.38) / 0.06) ** 2)) * f_mask
    d_wide = np.zeros_like(pos)
    d_wide[:, 0] = np.sign(px) * 0.035 * corner_mask

    # 3. mouthRound
    lip_mask = np.exp(-((px / 0.18) ** 2 + ((py + 0.38) / 0.07) ** 2)) * f_mask
    d_round = np.zeros_like(pos)
    d_round[:, 0] = -px * 0.18 * lip_mask
    d_round[:, 2] = 0.035 * lip_mask

    # 4. mouthSmile
    d_smile = np.zeros_like(pos)
    d_smile[:, 0] = np.sign(px) * 0.022 * corner_mask
    d_smile[:, 1] = 0.028 * corner_mask

    # 5 & 6. blinkLeft / blinkRight (upper eyelid fold closes over orbital socket)
    l_lid = np.exp(-(((px + 0.23) / 0.10) ** 2 + ((py - 0.14) / 0.045) ** 2)) * f_mask
    r_lid = np.exp(-(((px - 0.23) / 0.10) ** 2 + ((py - 0.14) / 0.045) ** 2)) * f_mask
    d_blink_l = np.zeros_like(pos)
    d_blink_l[:, 1] = -0.065 * l_lid
    d_blink_l[:, 2] = 0.035 * l_lid
    d_blink_r = np.zeros_like(pos)
    d_blink_r[:, 1] = -0.065 * r_lid
    d_blink_r[:, 2] = 0.035 * r_lid

    # 7 & 8. browUp / browDown
    brow_mask = np.exp(-(((np.abs(px) - 0.22) / 0.14) ** 2 + ((py - 0.24) / 0.06) ** 2)) * f_mask
    d_brow_up = np.zeros_like(pos)
    d_brow_up[:, 1] = 0.032 * brow_mask
    d_brow_down = np.zeros_like(pos)
    d_brow_down[:, 1] = -0.028 * brow_mask

    targets = {
        "jawOpen": d_jaw,
        "mouthWide": d_wide,
        "mouthRound": d_round,
        "mouthSmile": d_smile,
        "blinkLeft": d_blink_l,
        "blinkRight": d_blink_r,
        "browUp": d_brow_up,
        "browDown": d_brow_down,
    }
    return pos, normals, uv, indices, targets


def generate_sphere_mesh(radius: float, n_seg: int = 24) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate a UV-mapped sphere for the electric-blue/cyan eyeball (front at +Z)."""
    u = np.linspace(0.0, 1.0, n_seg, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n_seg, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    phi = (uu - 0.5) * 2.0 * math.pi
    theta = vv * math.pi
    x = radius * np.sin(theta) * np.sin(phi)
    y = radius * np.cos(theta)
    z = radius * np.sin(theta) * np.cos(phi)
    pos = np.stack([x, y, z], axis=-1).reshape(-1, 3).astype(np.float32)
    nrm = (pos / (radius + 1e-8)).astype(np.float32)
    # Map front +Z hemisphere smoothly onto center of iris texture
    uv = np.stack([0.5 + x / (radius * 2.1), 0.5 - y / (radius * 2.1)], axis=-1).reshape(-1, 2).astype(np.float32)
    idx = []
    for j in range(n_seg - 1):
        for i in range(n_seg - 1):
            a = j * n_seg + i
            b = a + 1
            c = (j + 1) * n_seg + i
            d = c + 1
            idx.extend([a, c, b, b, c, d])
    return pos, nrm, uv, np.array(idx, dtype=np.uint32)


def export_glb(out_path: Path) -> None:
    base_png, norm_png, mr_png, em_png = build_pbr_textures(512)
    eye_png, eye_em_png = build_eye_texture(256)
    pos, nrm, uv, idx, targets = generate_sculpted_head_mesh()
    epos, enrm, euv, eidx = generate_sphere_mesh(0.095, 24)

    bin_chunks: list[bytes] = []
    buffer_views: list[dict] = []
    accessors: list[dict] = []

    def add_bv(raw: bytes, target: int | None = None) -> int:
        offset = sum(len(c) for c in bin_chunks)
        padded = _pad4(raw)
        bin_chunks.append(padded)
        bv: dict = {"buffer": 0, "byteOffset": offset, "byteLength": len(raw)}
        if target is not None:
            bv["target"] = target
        buffer_views.append(bv)
        return len(buffer_views) - 1

    def add_acc(bv: int, comp_type: int, count: int, acc_type: str, mn=None, mx=None) -> int:
        acc: dict = {
            "bufferView": bv,
            "componentType": comp_type,
            "count": count,
            "type": acc_type,
        }
        if mn is not None:
            acc["min"] = mn
            acc["max"] = mx
        accessors.append(acc)
        return len(accessors) - 1

    # Head mesh buffers
    bv_pos = add_bv(pos.tobytes(), 34962)
    acc_pos = add_acc(bv_pos, 5126, len(pos), "VEC3", pos.min(axis=0).tolist(), pos.max(axis=0).tolist())
    bv_nrm = add_bv(nrm.tobytes(), 34962)
    acc_nrm = add_acc(bv_nrm, 5126, len(nrm), "VEC3")
    bv_uv = add_bv(uv.tobytes(), 34962)
    acc_uv = add_acc(bv_uv, 5126, len(uv), "VEC2")
    bv_idx = add_bv(idx.tobytes(), 34963)
    acc_idx = add_acc(bv_idx, 5125, len(idx), "SCALAR")

    morph_targets = []
    target_names = list(targets.keys())
    for name in target_names:
        dt = targets[name]
        bv_t = add_bv(dt.tobytes(), 34962)
        acc_t = add_acc(bv_t, 5126, len(dt), "VEC3", dt.min(axis=0).tolist(), dt.max(axis=0).tolist())
        morph_targets.append({"POSITION": acc_t})

    # Eye mesh buffers
    bv_epos = add_bv(epos.tobytes(), 34962)
    acc_epos = add_acc(bv_epos, 5126, len(epos), "VEC3", epos.min(axis=0).tolist(), epos.max(axis=0).tolist())
    bv_enrm = add_bv(enrm.tobytes(), 34962)
    acc_enrm = add_acc(bv_enrm, 5126, len(enrm), "VEC3")
    bv_euv = add_bv(euv.tobytes(), 34962)
    acc_euv = add_acc(bv_euv, 5126, len(euv), "VEC2")
    bv_eidx = add_bv(eidx.tobytes(), 34963)
    acc_eidx = add_acc(bv_eidx, 5125, len(eidx), "SCALAR")

    # Images
    img_bvs = [
        add_bv(base_png),
        add_bv(norm_png),
        add_bv(mr_png),
        add_bv(em_png),
        add_bv(eye_png),
        add_bv(eye_em_png),
    ]
    images = [{"bufferView": bv, "mimeType": "image/png"} for bv in img_bvs]
    textures = [{"source": i} for i in range(len(images))]

    gltf = {
        "asset": {"version": "2.0", "generator": "AI Trading Terminal Sculpted Android Generator"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [
            {"name": "AndroidHeadRoot", "children": [1, 2, 3]},
            {"name": "SculptedAndroidHead", "mesh": 0},
            {"name": "LeftEye", "mesh": 1, "translation": [-0.23, 0.11, 0.625]},
            {"name": "RightEye", "mesh": 1, "translation": [0.23, 0.11, 0.625]},
        ],
        "meshes": [
            {
                "name": "HeadMesh",
                "weights": [0.0] * len(target_names),
                "extras": {"targetNames": target_names},
                "primitives": [
                    {
                        "attributes": {"POSITION": acc_pos, "NORMAL": acc_nrm, "TEXCOORD_0": acc_uv},
                        "indices": acc_idx,
                        "material": 0,
                        "targets": morph_targets,
                    }
                ],
            },
            {
                "name": "EyeMesh",
                "primitives": [
                    {
                        "attributes": {"POSITION": acc_epos, "NORMAL": acc_enrm, "TEXCOORD_0": acc_euv},
                        "indices": acc_eidx,
                        "material": 1,
                    }
                ],
            },
        ],
        "materials": [
            {
                "name": "AndroidHeadPBR",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicRoughnessTexture": {"index": 2},
                    "metallicFactor": 1.0,
                    "roughnessFactor": 1.0,
                },
                "normalTexture": {"index": 1, "scale": 1.15},
                "emissiveTexture": {"index": 3},
                "emissiveFactor": [1.0, 1.0, 1.0],
            },
            {
                "name": "CyanEyePBR",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 4},
                    "metallicFactor": 0.1,
                    "roughnessFactor": 0.15,
                },
                "emissiveTexture": {"index": 5},
                "emissiveFactor": [1.2, 1.2, 1.2],
            },
        ],
        "textures": textures,
        "images": images,
        "buffers": [{"byteLength": sum(len(c) for c in bin_chunks)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }

    json_bytes = _pad4(json.dumps(gltf, separators=(",", ":")).encode("utf-8"), fill=b" ")
    bin_bytes = b"".join(bin_chunks)
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total_len))
        f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        f.write(json_bytes)
        f.write(struct.pack("<II", len(bin_bytes), 0x004E4942))
        f.write(bin_bytes)
    print(f"Wrote {out_path} ({total_len} bytes, {len(pos)} head vertices, {len(target_names)} morph targets)")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    export_glb(root / "frontend" / "public" / "models" / "female_android_head.glb")
