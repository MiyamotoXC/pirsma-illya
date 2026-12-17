"""基于角色选定立绘自动生成键鼠同步模组参数（精准定位双肩、腰际桌沿与原立绘肤色/衣袖/描边配色）。"""
from pathlib import Path
import numpy as np
from PIL import Image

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


def _sample_palette(rgba, alpha, cx, chin_y, waist_y, face_w):
    """直接从角色选定立绘采样真实肤色、衣袖主色/阴影色与描边色，保证双臂与原立绘无缝融合。"""
    h, w = rgba.shape[:2]
    r = rgba[:, :, 0].astype(np.float32)
    g = rgba[:, :, 1].astype(np.float32)
    b = rgba[:, :, 2].astype(np.float32)

    # 1. 采样脸颊肤色（下巴上方小块）
    fy0 = max(0, int((chin_y - 0.08) * h))
    fy1 = min(h, int((chin_y - 0.015) * h))
    fx0 = max(0, int((cx - face_w * 0.35) * w))
    fx1 = min(w, int((cx + face_w * 0.35) * w))
    skin_mask = (
        alpha[fy0:fy1, fx0:fx1]
        & (r[fy0:fy1, fx0:fx1] > 175) & (g[fy0:fy1, fx0:fx1] > 125)
        & ((r[fy0:fy1, fx0:fx1] - b[fy0:fy1, fx0:fx1]) >= 12)
        & ((g[fy0:fy1, fx0:fx1] - b[fy0:fy1, fx0:fx1]) >= 2)
    )
    if skin_mask.sum() >= 12:
        pts = rgba[fy0:fy1, fx0:fx1][skin_mask][:, :3]
        skin_rgb = np.median(pts, axis=0)
    else:
        skin_rgb = np.array([255.0, 234.0, 222.0])

    # 2. 采样衣袖与胸口上衣主色（下巴下方到腰际之间，排除暗色描边与肤色）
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
        # 取亮度中上段作为袖子主色，避免被暗阴影或领结拉黑
        bright = cpts[np.percentile(luma[cloth_mask], 55) <= (0.299 * cpts[:, 0] + 0.587 * cpts[:, 1] + 0.114 * cpts[:, 2])]
        sleeve_rgb = np.median(bright if len(bright) >= 10 else cpts, axis=0)
    else:
        sleeve_rgb = np.array([248.0, 240.0, 246.0])

    # 3. 采样原立绘细描边暗色（上半身边缘较暗像素）
    dark_mask = sub_a & (luma >= 35) & (luma <= 115)
    if dark_mask.sum() >= 12:
        outline_rgb = np.median(sub_rgb[dark_mask], axis=0)
    else:
        outline_rgb = np.array([108.0, 78.0, 88.0])

    # 4. 采样点缀色（高饱和部分作为袖口饰带，否则用袖子加深色）
    sat = sub_rgb.max(axis=2) - sub_rgb.min(axis=2)
    accent_mask = sub_a & (sat > 55) & (luma > 75) & (luma < 235)
    if accent_mask.sum() >= 15:
        cuff_rgb = np.median(sub_rgb[accent_mask], axis=0)
    else:
        cuff_rgb = sleeve_rgb * 0.82

    return dict(
        skinColor=_rgb_hex(skin_rgb),
        skinShade=_shade_hex(skin_rgb, 0.92),
        sleeveColor=_rgb_hex(sleeve_rgb),
        sleeveShade=_shade_hex(sleeve_rgb, 0.88),
        cuffColor=_rgb_hex(cuff_rgb),
        outlineColor=_rgb_hex(outline_rgb),
    )


def _detect_face_chin(portrait_path):
    """直接基于立绘图像检测真实面部中心、眼睛、下巴、腰际与配色，兼容 2~4 头身任意 Q 版立绘。"""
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

    # 在人物上半身水平中央 [0.22w, 0.78w] 寻找脸颊肤色核心区（铁律 R > G > B，排除粉发/银发/白裙）
    r = rgba[:, :, 0].astype(np.float32)
    g = rgba[:, :, 1].astype(np.float32)
    b = rgba[:, :, 2].astype(np.float32)
    skin = (
        alpha
        & (r > 185) & (g > 135) & (b > 100)
        & ((r - b) >= 16) & ((r - b) <= 95)
        & ((r - g) >= 6) & ((r - g) <= 55)
        & ((g - b) >= 4) & ((g - b) <= 45)
    )
    x0 = int(w * 0.22)
    x1 = int(w * 0.78)
    y0 = top + int(body_h * 0.18)
    y1 = top + int(body_h * 0.54)
    sub_skin = skin[y0:y1, x0:x1]

    gap_bridge = max(6, int(w * 0.04))
    row_widths = np.zeros(sub_skin.shape[0], dtype=np.int32)
    row_centers = np.zeros(sub_skin.shape[0], dtype=np.float32)
    for idx in range(sub_skin.shape[0]):
        row = sub_skin[idx]
        if not row.any():
            continue
        cuts = np.flatnonzero(np.diff(np.r_[False, row, False])).reshape(-1, 2)
        merged = [list(cuts[0])]
        for seg in cuts[1:]:
            if seg[0] - merged[-1][1] <= gap_bridge:
                merged[-1][1] = int(seg[1])
            else:
                merged.append([int(seg[0]), int(seg[1])])
        best = max(merged, key=lambda c: c[1] - c[0])
        row_widths[idx] = int(best[1] - best[0])
        row_centers[idx] = x0 + (best[0] + best[1]) * 0.5

    peak_w = int(row_widths.max())
    if peak_w < max(16, int(w * 0.08)):
        return None

    peak_row = int(np.argmax(row_widths))
    top_thresh = max(10, int(peak_w * 0.30))
    face_top = peak_row
    while face_top > 0 and row_widths[face_top - 1] >= top_thresh:
        face_top -= 1

    chin_thresh = max(10, int(peak_w * 0.28))
    face_bot = peak_row
    miss = 0
    while face_bot < len(row_widths) - 1:
        if row_widths[face_bot + 1] >= chin_thresh:
            face_bot += 1
            miss = 0
        elif miss < 4 and face_bot + 2 < len(row_widths) and row_widths[face_bot + 2] >= chin_thresh:
            face_bot += 1
            miss += 1
        else:
            break

    abs_face_top = y0 + face_top
    abs_face_bot = y0 + face_bot
    valid_c = row_centers[max(0, peak_row - 6):min(len(row_centers), peak_row + 7)]
    valid_c = valid_c[valid_c > 0]
    face_cx = float(np.median(valid_c)) / w if len(valid_c) else 0.5
    face_w = max(0.16, peak_w / float(w))
    chin_y = min(0.56, max(0.22, (abs_face_bot + h * 0.014) / h))
    eye_y = max(0.12, (abs_face_top + (abs_face_bot - abs_face_top) * 0.40) / h)
    # 桌沿放到胸下/腰际（下巴下方约 18%~22% 身高处，自然露出领口、胸口与双肩）
    torso_span = max(0.15, min(0.22, (bot / h - chin_y) * 0.30))
    waist_y = min(0.72, chin_y + torso_span)
    shoulder_y = chin_y + torso_span * 0.42
    # Q 版少女肩宽紧贴衣领两侧（大头 Q 版肩膀远窄于头宽）
    shoulder_half = max(0.058, min(0.092, face_w * 0.14))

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


def build_desk_module(role, product=""):
    """为指定角色计算键鼠同步模组的精准双肩、腰际桌沿与立绘配色。"""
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
            chinY=round(chin_y, 4),
            waistY=round(min(0.72, chin_y + 0.19), 4),
            faceCenterX=round(cx, 4),
            faceWidth=round(fw, 4),
            eyeY=round((float(eye_l[1]) + float(eye_l[3])) * 0.5, 4),
            shoulderLeftX=round(max(0.22, cx - 0.11), 4),
            shoulderRightX=round(min(0.78, cx + 0.11), 4),
            shoulderY=round(chin_y + 0.055, 4),
            skinColor="#FFECDF",
            skinShade="#F2D7C6",
            sleeveColor="#FFF4F8",
            sleeveShade="#E6D5DF",
            cuffColor="#C83A77",
            outlineColor="#6A4556",
        )

    # 若存在手工精标 landmarks.json 且肩部位置有效，优先使用真实肩关节坐标并向内微收贴合衣领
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
