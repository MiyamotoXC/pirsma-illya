"""基于角色选定立绘自动生成键鼠同步模组参数与趴桌净空副模型资产。"""
import json
import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

import auto_landmarks as auto
import library as lib


def _rgb_hex(rgb):
    return "#{:02X}{:02X}{:02X}".format(
        int(max(0, min(255, round(rgb[0])))),
        int(max(0, min(255, round(rgb[1])))),
        int(max(0, min(255, round(rgb[2])))),
    )


def _shade_hex(rgb, factor):
    return _rgb_hex((rgb[0] * factor, rgb[1] * factor, rgb[2] * factor))


def _forward_pt_896(x, y):
    """连续平滑二维前倾弓背低头位移场（896 空间源坐标 -> 目标坐标，瘦高精致比例）。"""
    cx = 448.0
    w_head = 0.5 * (1.0 - math.tanh((y - 322.0) / 20.0))
    dy_head = 14.0 * w_head
    dy_torso = (1.0 - w_head) * (-0.17 * max(0.0, y - 322.0))
    ny = y + dy_head + dy_torso
    persp_x = 0.94 - 0.08 * min(1.0, max(0.0, y / 896.0))
    torso_w = 1.0 + 0.02 * (1.0 - w_head)
    nx = cx + (x - cx) * persp_x * torso_w + 1.5 * w_head
    return (nx, ny)


def _build_continuous_warp_grid(size=896):
    """预计算目标像素 (dx, dy) -> 源像素 (sx, sy) 反向映射网格。"""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float64)
    sx = xx.copy()
    sy = yy.copy()
    cx = 448.0
    for _ in range(6):
        w_head = 0.5 * (1.0 - np.tanh((sy - 322.0) / 20.0))
        fy = sy + 14.0 * w_head + (1.0 - w_head) * (-0.17 * np.maximum(0.0, sy - 322.0))
        sy = sy + (yy - fy)
        persp_x = 0.94 - 0.08 * np.clip(sy / 896.0, 0.0, 1.0)
        torso_w = 1.0 + 0.02 * (1.0 - w_head)
        fx = cx + (sx - cx) * persp_x * torso_w + 1.5 * w_head
        sx = sx + (xx - fx)
    return sx, sy


def _apply_continuous_warp(im, sx, sy):
    """对 RGBA 图像执行预乘 Alpha 双线性反向重采样。"""
    arr = np.asarray(im).astype(np.float32)
    h, w = arr.shape[:2]
    valid = (sx >= 0.0) & (sx <= w - 1.001) & (sy >= 0.0) & (sy <= h - 1.001)
    sx_c = np.clip(sx, 0.0, w - 1.001)
    sy_c = np.clip(sy, 0.0, h - 1.001)
    x0 = np.floor(sx_c).astype(np.int32)
    y0 = np.floor(sy_c).astype(np.int32)
    fx = (sx_c - x0)[:, :, None]
    fy = (sy_c - y0)[:, :, None]

    prem = arr.copy()
    prem[:, :, :3] *= (prem[:, :, 3:4] / 255.0)
    out = (
        prem[y0, x0] * (1.0 - fx) * (1.0 - fy)
        + prem[y0, x0 + 1] * fx * (1.0 - fy)
        + prem[y0 + 1, x0] * (1.0 - fx) * fy
        + prem[y0 + 1, x0 + 1] * fx * fy
    )
    out[~valid] = 0.0
    alp = out[:, :, 3:4]
    rgb = np.where(alp > 0.5, out[:, :, :3] * 255.0 / np.maximum(alp, 1e-3), 0.0)
    res = np.concatenate([rgb, alp], axis=2).clip(0, 255).astype(np.uint8)
    return Image.fromarray(res)


def _sample_palette(rgba, alpha, cx, chin_y, waist_y, face_w):
    """从角色选定立绘采样真实肤色（兼容白皙皮与小麦皮）、衣袖主色/阴影色与分色描边色。"""
    h, w = rgba.shape[:2]
    r = rgba[:, :, 0].astype(np.float32)
    g = rgba[:, :, 1].astype(np.float32)
    b = rgba[:, :, 2].astype(np.float32)

    fy0 = max(0, int((chin_y - 0.08) * h))
    fy1 = min(h, int((chin_y - 0.015) * h))
    fx0 = max(0, int((cx - face_w * 0.35) * w))
    fx1 = min(w, int((cx + face_w * 0.35) * w))
    sub_r, sub_g, sub_b = r[fy0:fy1, fx0:fx1], g[fy0:fy1, fx0:fx1], b[fy0:fy1, fx0:fx1]
    light_skin = (sub_r > 195) & (sub_g > 150) & ((sub_r - sub_b) >= 14) & ((sub_g - sub_b) >= 3)
    tan_skin = (sub_r > 175) & (sub_g > 115) & ((sub_r - sub_b) >= 50) & ((sub_r - sub_g) >= 20)
    skin_mask = alpha[fy0:fy1, fx0:fx1] & (light_skin | tan_skin)
    if skin_mask.sum() >= 12:
        pts = rgba[fy0:fy1, fx0:fx1][skin_mask][:, :3]
        skin_rgb = np.median(pts, axis=0)
    else:
        skin_rgb = np.array([253.0, 234.0, 224.0])

    sy0 = max(0, int((chin_y + 0.025) * h))
    sy1 = min(h, int((waist_y - 0.01) * h))
    sx0 = max(0, int((cx - max(0.16, face_w * 0.65)) * w))
    sx1 = min(w, int((cx + max(0.16, face_w * 0.65)) * w))
    sub_a = alpha[sy0:sy1, sx0:sx1]
    sub_rgb = rgba[sy0:sy1, sx0:sx1, :3].astype(np.float32)
    luma = 0.299 * sub_rgb[:, :, 0] + 0.587 * sub_rgb[:, :, 1] + 0.114 * sub_rgb[:, :, 2]
    cloth_mask = sub_a & (luma > 95)
    if cloth_mask.sum() >= 20:
        cpts = sub_rgb[cloth_mask]
        bright = cpts[np.percentile(luma[cloth_mask], 55) <= (0.299 * cpts[:, 0] + 0.587 * cpts[:, 1] + 0.114 * cpts[:, 2])]
        sleeve_rgb = np.median(bright if len(bright) >= 10 else cpts, axis=0)
    else:
        sleeve_rgb = np.array([248.0, 240.0, 246.0])

    dark_mask = sub_a & (luma >= 35) & (luma <= 115)
    if dark_mask.sum() >= 12:
        outline_rgb = np.median(sub_rgb[dark_mask], axis=0)
    else:
        outline_rgb = np.array([108.0, 78.0, 88.0])

    sat = sub_rgb.max(axis=2) - sub_rgb.min(axis=2)
    accent_mask = sub_a & (sat > 55) & (luma > 75) & (luma < 235)
    if accent_mask.sum() >= 15:
        cuff_rgb = np.median(sub_rgb[accent_mask], axis=0)
    else:
        cuff_rgb = sleeve_rgb * 0.82

    return dict(
        armStyle="full_sleeve",
        hasDeskModel=False,
        collarAsset="",
        skinColor=_rgb_hex(skin_rgb),
        skinShade=_shade_hex(skin_rgb, 0.92),
        skinLine=_shade_hex(skin_rgb, 0.52),
        sleeveColor=_rgb_hex(sleeve_rgb),
        sleeveShade=_shade_hex(sleeve_rgb, 0.88),
        sleeveHi=_rgb_hex(np.minimum(255.0, sleeve_rgb * 1.08 + 12.0)),
        sleeveLine=_shade_hex(sleeve_rgb, 0.52),
        cuffColor=_rgb_hex(cuff_rgb),
        cuffHi=_rgb_hex(np.minimum(255.0, cuff_rgb * 1.15 + 18.0)),
        cuffDark=_shade_hex(cuff_rgb, 0.80),
        cuffLine=_shade_hex(cuff_rgb, 0.52),
        gloveColor=_rgb_hex(skin_rgb),
        gloveShade=_shade_hex(skin_rgb, 0.91),
        gloveLine=_shade_hex(skin_rgb, 0.54),
        outlineColor=_rgb_hex(outline_rgb),
    )


def _detect_face_chin(portrait_path):
    """基于全肤色脸颊核心连通域检测真实面部中心、眼睛、下巴与双肩，兼容 2~4 头身与不同肤色 Q 版立绘。"""
    with Image.open(portrait_path) as im:
        rgba = np.asarray(im.convert("RGBA"))
    h, w = rgba.shape[:2]
    alpha = rgba[:, :, 3] > 60
    yy, xx = np.nonzero(alpha)
    if not len(yy):
        return None
    top = int(yy.min())
    bot = int(yy.max())
    body_h = max(1, bot - top)

    r = rgba[:, :, 0].astype(np.float32)
    g = rgba[:, :, 1].astype(np.float32)
    b = rgba[:, :, 2].astype(np.float32)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    light_skin = (r > 205) & (g > 160) & (b > 135) & ((r - b) >= 16) & ((r - b) <= 80) & ((r - g) >= 8) & ((g - b) >= 4)
    tan_skin = (r > 180) & (g > 120) & (b > 85) & ((r - b) >= 55) & ((r - g) >= 22) & ((g - b) >= 15)
    skin = alpha & (luma > 135) & (light_skin | tan_skin)

    x0 = int(w * 0.22)
    x1 = int(w * 0.78)
    y0 = top + int(body_h * 0.14)
    y1 = top + int(body_h * 0.54)
    sub_skin = skin[y0:y1, x0:x1]

    row_widths = np.zeros(sub_skin.shape[0], dtype=np.int32)
    row_centers = np.zeros(sub_skin.shape[0], dtype=np.float32)
    for idx in range(sub_skin.shape[0]):
        row = sub_skin[idx]
        if not row.any():
            continue
        cuts = np.flatnonzero(np.diff(np.r_[False, row, False])).reshape(-1, 2)
        best = max(cuts, key=lambda c: c[1] - c[0])
        row_widths[idx] = int(best[1] - best[0])
        row_centers[idx] = x0 + (best[0] + best[1]) * 0.5

    if len(row_widths) < 12 or int(row_widths.max()) < max(16, int(w * 0.08)):
        return None

    smooth_w = np.convolve(row_widths, np.ones(9) / 9.0, mode="same")
    peak_row = int(np.argmax(smooth_w))
    win = row_widths[max(0, peak_row - 6):min(len(row_widths), peak_row + 7)]
    peak_w = int(np.percentile(win, 90))

    face_top = peak_row
    while face_top > 0 and row_widths[face_top - 1] >= max(8, peak_w * 0.24):
        face_top -= 1

    face_bot = peak_row
    while face_bot < len(row_widths) - 1 and row_widths[face_bot + 1] >= max(8, peak_w * 0.24):
        face_bot += 1

    abs_face_top = y0 + face_top
    abs_face_bot = y0 + face_bot
    valid_c = row_centers[max(0, peak_row - 6):min(len(row_centers), peak_row + 7)]
    valid_c = valid_c[valid_c > 0]
    face_cx = float(np.median(valid_c)) / w if len(valid_c) else 0.5
    face_w = max(0.16, peak_w / float(w))
    chin_y = min(0.56, max(0.22, (abs_face_bot + h * 0.012) / h))
    eye_y = max(0.12, (abs_face_top + (abs_face_bot - abs_face_top) * 0.42) / h)

    torso_span = max(0.14, min(0.21, (bot / h - chin_y) * 0.28))
    waist_y = min(0.72, chin_y + torso_span)
    shoulder_y = chin_y + torso_span * 0.38
    shoulder_half = max(0.048, min(0.085, face_w * 0.27))

    palette = _sample_palette(rgba, alpha, face_cx, chin_y, waist_y, face_w)
    result = dict(
        chinY=round(chin_y, 4),
        waistY=round(waist_y, 4),
        faceCenterX=round(face_cx, 4),
        faceWidth=round(face_w, 4),
        eyeY=round(eye_y, 4),
        shoulderLeftX=round(max(0.18, face_cx - shoulder_half), 4),
        shoulderRightX=round(min(0.82, face_cx + shoulder_half), 4),
        shoulderY=round(shoulder_y, 4),
    )
    result.update(palette)
    return result


def _bake_illya_desk_assets(pack_dir, portrait_path):
    """为伊莉雅烘焙趴桌净空副模型（不改动原 body.png/pet.model3.json）及纯净翻领前景遮罩。"""
    model_dir = pack_dir / "model"
    model_json_path = model_dir / "pet.model3.json"
    body_path = model_dir / "body.png"
    if not (model_json_path.is_file() and body_path.is_file()):
        return None

    body_im = Image.open(body_path).convert("RGBA")
    tw, th = body_im.size  # (768, 1024)

    # 直接在原生 768x1024 body.png 上精准擦除左右旧裸肩残桩及右侧未拆净的半条残粉袖/金边/白手套
    # （绝不向原透明空洞填色，避免受 Cubism ArtMesh 洞口无三角网格影响；斗篷背衬由 WPF 矢量层平滑绘制）
    arr_tex = np.asarray(body_im).copy()
    yy_t, xx_t = np.mgrid[0:th, 0:tw]
    rt, gt, bt, at = arr_tex[:, :, 0].astype(int), arr_tex[:, :, 1].astype(int), arr_tex[:, :, 2].astype(int), arr_tex[:, :, 3]

    # 保护高置信度金发（暖米色 g>b 且明度适中，位于 y < 445）与中央白色花瓣翻领
    is_collar_t = (at > 170) & (rt > 226) & (gt > 208) & (bt > 218) & (np.abs(rt - bt) < 26) & (xx_t >= 312) & (xx_t <= 456) & (yy_t <= 395)
    is_hair_t = (at > 150) & ((gt - bt) >= 5) & (rt < 232) & (np.abs(rt - gt) < 26) & (yy_t <= 475)
    # 保护中央粉色束腰胸衣与原有内侧浅紫斗篷边
    is_torso_core = (xx_t >= 332) & (xx_t <= 434) & (yy_t >= 350) & (yy_t <= 560)
    is_inner_cape = (at > 150) & ((bt - gt) >= 14) & (bt > 175) & (rt < 232) & (xx_t >= 295) & (xx_t <= 455) & (yy_t >= 380) & (yy_t <= 545)

    # 左肩裸肩残桩区 + 右肩裸肩与右侧未拆净的粉袖/金护腕/白手套残块区
    left_stub_t = (at > 15) & (xx_t >= 285) & (xx_t <= 340) & (yy_t >= 330) & (yy_t <= 430) & (~is_collar_t) & (~is_hair_t) & (~is_torso_core) & (~is_inner_cape)
    right_stub_t = (at > 15) & (xx_t >= 426) & (xx_t <= 565) & (yy_t >= 330) & (yy_t <= 565) & (~is_collar_t) & (~is_hair_t) & (~is_torso_core) & (~is_inner_cape)

    stub_im = Image.fromarray(((left_stub_t | right_stub_t).astype(np.uint8) * 255))
    stub_dil_t = np.asarray(stub_im.filter(ImageFilter.MaxFilter(3))) > 128
    erase_t = stub_dil_t & (~is_collar_t) & (~is_hair_t) & (~is_torso_core) & (~is_inner_cape)
    arr_tex[erase_t] = [0, 0, 0, 0]

    body_desk_im = Image.fromarray(arr_tex)
    body_desk_path = model_dir / "body_desk.png"
    body_desk_im.save(body_desk_path)

    # 为趴桌副模型生成同尺寸透明手臂贴图与 pet.desk.model3.json
    manifest = json.loads(model_json_path.read_text("utf-8-sig"))
    new_textures = []
    for tex_rel in manifest["FileReferences"]["Textures"]:
        if tex_rel == "body.png":
            new_textures.append("body_desk.png")
        elif tex_rel in ("arm.png", "armRight.png"):
            orig_arm = model_dir / tex_rel
            aw, ah = Image.open(orig_arm).size if orig_arm.is_file() else (64, 64)
            blank_name = "blank_" + tex_rel
            Image.new("RGBA", (aw, ah), (0, 0, 0, 0)).save(model_dir / blank_name)
            new_textures.append(blank_name)
        else:
            new_textures.append(tex_rel)
    desk_manifest = json.loads(json.dumps(manifest))
    desk_manifest["FileReferences"]["Textures"] = new_textures
    (model_dir / "pet.desk.model3.json").write_text(
        json.dumps(desk_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 通过真实 Cubism render_model.py 渲染 pet.model3.json 的 desk_mode=1 俯身帧，
    # 100% 亚像素级提取与运行端实时帧严丝合缝对齐的纯净白色花瓣翻领前景遮罩
    import os
    import subprocess
    render_py = Path(__file__).with_name("render_model.py")
    motions_json = lib.WORKBENCH / "通用模板" / "basic_motions.json"
    p = subprocess.Popen(
        [str(lib.PYTHON), str(render_py), str(model_json_path), str(motions_json)],
        cwd=str(lib.BASE),
        env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent)),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    req_line = b"0 0 0 0 idle 0 1 896 neutral 0 0 0 0 0 0 0 1\n"
    n_bytes = 896 * 896 * 4
    buf = b""
    try:
        for _ in range(3):
            p.stdin.write(req_line)
            p.stdin.flush()
            buf = p.stdout.read(n_bytes)
    finally:
        try:
            p.stdin.close()
            p.kill()
        except Exception:
            pass

    bgra = np.frombuffer(buf, np.uint8).reshape(896, 896, 4).astype(np.float32)
    alp = bgra[:, :, 3:4]
    rgb_u = np.where(alp > 0.5, bgra[:, :, 2::-1] * 255.0 / np.maximum(alp, 1.0), 0.0)
    live_896 = Image.fromarray(np.concatenate([rgb_u, alp], axis=2).clip(0, 255).astype(np.uint8))

    cs_arr = np.asarray(live_896)
    sr, sg, sb, sa = cs_arr[:, :, 0].astype(int), cs_arr[:, :, 1].astype(int), cs_arr[:, :, 2].astype(int), cs_arr[:, :, 3]
    s_not_hair = ~((sa > 120) & ((sg - sb) >= 7) & (sr < 232) & (np.abs(sr - sg) < 28))
    s_not_cape = ~((sa > 100) & ((sb - sg) > 10) & (sb > 155) & (sr < 238))

    # 连续俯身场后翻领真实区间（适配 0.94x 瘦高网格）
    cc_poly = Image.new("L", (896, 896), 0)
    ImageDraw.Draw(cc_poly).polygon([
        (402, 314), (467, 310), (528, 314), (512, 352), (488, 361), (442, 361), (406, 352)
    ], fill=255)
    cc_mask = (np.asarray(cc_poly) > 128) & s_not_hair & s_not_cape
    cc_mask_im = Image.fromarray((cc_mask.astype(np.uint8) * 255)).filter(ImageFilter.GaussianBlur(0.5))
    collar_warped = live_896.copy()
    collar_warped.putalpha(ImageChops.multiply(live_896.getchannel("A"), cc_mask_im))

    cw_arr = np.array(collar_warped)
    yy_c, xx_c = np.mgrid[0:896, 0:896]
    cr, cg, cb, ca = cw_arr[:, :, 0].astype(int), cw_arr[:, :, 1].astype(int), cw_arr[:, :, 2].astype(int), cw_arr[:, :, 3]
    spot_mask = (xx_c >= 395) & (xx_c <= 416) & (yy_c >= 334) & (yy_c <= 352) & (ca > 35) & (cr < 218) & ((cb - cg) >= 8)
    cw_arr[spot_mask, 3] = 0

    assets_dir = lib.BASE / "场景" / "desk_assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    collar_rel = "场景/desk_assets/illya_collar.png"
    Image.fromarray(cw_arr).save(lib.BASE / collar_rel)

    sh_l_896 = _forward_pt_896(414.0, 345.0)
    sh_r_896 = _forward_pt_896(500.0, 344.0)

    return dict(
        armStyle="detached_glove",
        hasDeskModel=True,
        collarAsset=collar_rel,
        chinY=0.358,
        waistY=0.470,
        faceCenterX=0.506,
        faceWidth=0.265,
        eyeY=0.252,
        shoulderLeftX=round(sh_l_896[0] / 896.0, 4),
        shoulderRightX=round(sh_r_896[0] / 896.0, 4),
        shoulderY=round((sh_l_896[1] + sh_r_896[1]) * 0.5 / 896.0, 4),
        skinColor="#FDEAE0",
        skinShade="#F0D2C5",
        skinLine="#8C5358",
        sleeveColor="#F8A3C2",
        sleeveShade="#E482A6",
        sleeveHi="#FFD0E2",
        sleeveLine="#843E55",
        cuffColor="#EAB842",
        cuffHi="#FBE07A",
        cuffDark="#C58E26",
        cuffLine="#7D5320",
        gloveColor="#FDF3F9",
        gloveShade="#E7D0E4",
        gloveLine="#8D647A",
        outlineColor="#8E5C70",
    )


def build_desk_module(role, product=""):
    """为指定角色计算键鼠同步模组的精准双肩、腰际桌沿、袖型与立绘分色描边配置。"""
    if product:
        lib.switch_product(product)
    active_path = lib.PACKS / "active.json"
    active = lib.read(active_path) if active_path.is_file() else {}
    ver = active.get(role)
    if not ver:
        raise ValueError("角色尚未发布：" + str(role))
    pack_dir = lib.PACKS / ver
    pack = lib.read(pack_dir / "pack.json")
    portrait = pack_dir / pack["portrait"]

    detected = _detect_face_chin(portrait)
    if detected is None:
        lm_path = pack_dir / "model" / "landmarks.json"
        marks = lib.read(lm_path) if lm_path.is_file() else auto.portrait(portrait)
        mouth = marks.get("mouth") or [0.46, 0.25, 0.54, 0.27]
        eye_l = marks.get("eyeL") or [0.39, 0.18, 0.48, 0.23]
        eye_r = marks.get("eyeR") or [0.52, 0.18, 0.61, 0.23]
        chin_y = min(0.56, max(0.22, float(mouth[3]) + 0.035))
        cx = (float(eye_l[0]) + float(eye_r[2])) * 0.5
        fw = max(0.18, float(eye_r[2]) - float(eye_l[0]))
        detected = dict(
            armStyle="full_sleeve",
            hasDeskModel=False,
            collarAsset="",
            chinY=round(chin_y, 4),
            waistY=round(min(0.72, chin_y + 0.18), 4),
            faceCenterX=round(cx, 4),
            faceWidth=round(fw, 4),
            eyeY=round((float(eye_l[1]) + float(eye_l[3])) * 0.5, 4),
            shoulderLeftX=round(max(0.22, cx - 0.075), 4),
            shoulderRightX=round(min(0.78, cx + 0.075), 4),
            shoulderY=round(chin_y + 0.055, 4),
            skinColor="#FDEAE0",
            skinShade="#F0D2C5",
            skinLine="#8C5358",
            sleeveColor="#FFF4F8",
            sleeveShade="#E6D5DF",
            sleeveHi="#FFFFFF",
            sleeveLine="#7A5A6B",
            cuffColor="#C83A77",
            cuffHi="#E2649B",
            cuffDark="#A2295D",
            cuffLine="#6E2244",
            gloveColor="#FDEAE0",
            gloveShade="#F0D2C5",
            gloveLine="#8C5358",
            outlineColor="#6A4556",
        )

    lm_path = pack_dir / "model" / "landmarks.json"
    if lm_path.is_file():
        marks = lib.read(lm_path)
        limbs = marks.get("limbs") or {}
        ws = limbs.get("waveShoulder")
        rs = limbs.get("rightShoulder")
        if ws and rs and abs(float(ws[1]) - detected["shoulderY"]) < 0.09:
            cx_lm = (float(ws[0]) + float(rs[0])) * 0.5
            half_lm = min(0.105, abs(float(rs[0]) - float(ws[0])) * 0.42)
            detected["shoulderLeftX"] = round(cx_lm - half_lm, 4)
            detected["shoulderRightX"] = round(cx_lm + half_lm, 4)
            detected["shoulderY"] = round((float(ws[1]) + float(rs[1])) * 0.5 + 0.012, 4)

    if role == "illya":
        illya_override = _bake_illya_desk_assets(pack_dir, portrait)
        if illya_override is not None:
            detected.update(illya_override)

    cfg_path = lib.BASE / "场景" / "desk_modules.json"
    data = lib.read(cfg_path) if cfg_path.is_file() else {}
    data[role] = detected
    lib.write(cfg_path, data)
    return data[role]


if __name__ == "__main__":
    import sys
    prod = sys.argv[1] if len(sys.argv) > 1 else "魔伊"
    lib.switch_product(prod)
    active = lib.read(lib.PACKS / "active.json")
    for r in active:
        print(prod, r, build_desk_module(r, prod))
