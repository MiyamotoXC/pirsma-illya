"""基于角色选定立绘自动生成 Bongo Cat 风格键鼠同步模组参数（精准定位头部与桌沿贴合点）。"""
from pathlib import Path
import numpy as np
from PIL import Image

import auto_landmarks as auto
import library as lib


def _detect_face_chin(portrait_path):
    """直接基于立绘图像检测真实面部中心、眼睛高度与下巴位置，兼容 2~4 头身任意 Q 版立绘。"""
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

    # 在人物上半身水平中央 [0.22w, 0.78w] 寻找脸颊肤色核心区（铁律 R > G > B，自动排除粉发/银发/白裙）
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

    # 逐行统计脸颊有效跨度：合并间距不超过 4% 图宽的碎段（防止细嘴唇线或刘海细丝把脸颊截断）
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

    # 从脸颊最宽处向下追踪到下巴底边（允许跨过 4px 内的细嘴唇暗线，遇到持续收窄即止）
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
    chin_y = min(0.58, max(0.22, (abs_face_bot + h * 0.016) / h))
    eye_y = max(0.12, (abs_face_top + (abs_face_bot - abs_face_top) * 0.40) / h)
    return dict(
        chinY=round(chin_y, 4),
        faceCenterX=round(face_cx, 4),
        faceWidth=round(face_w, 4),
        eyeY=round(eye_y, 4),
    )


def build_desk_module(role, product=""):
    """为指定角色计算键鼠趴桌模组的精准头部锚点（下巴位置、脸心与脸宽）。"""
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
        detected = dict(
            chinY=round(min(0.62, max(0.22, float(mouth[3]) + 0.035)), 4),
            faceCenterX=round((float(eye_l[0]) + float(eye_r[2])) * 0.5, 4),
            faceWidth=round(max(0.18, float(eye_r[2]) - float(eye_l[0])), 4),
            eyeY=round((float(eye_l[1]) + float(eye_l[3])) * 0.5, 4),
        )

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
