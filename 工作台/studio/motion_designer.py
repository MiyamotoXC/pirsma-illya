"""Keyword-driven smooth motion curve designer for desktop pets.

Produces continuous, bounded keyframe tracks compatible with render_model.py
(monotone cubic Hermite interpolation) and Motions.cs.
"""
import hashlib
import json
import re
from pathlib import Path

import library as lib
import online

MAX_SPECIAL_MOTIONS = 10
BASIC_MOTION_IDS = frozenset({
    "walk", "wave", "sit", "sideLay",
    "hop", "bow", "nod", "shake", "stretch", "sleep", "cheer",
    "clap", "tiltHead", "shy", "typing", "yawn", "spin",
})
BASIC_MOTION_LABELS = [
    ("idle", "站立"),
    ("walk", "走动"),
    ("wave", "挥手"),
    ("sit", "坐立"),
    ("sideLay", "躺下"),
    ("hop", "跳跃"),
    ("bow", "鞠躬"),
    ("nod", "点头"),
    ("shake", "摇头"),
    ("stretch", "伸懒腰"),
    ("sleep", "打瞌睡"),
    ("cheer", "欢呼"),
    ("clap", "鼓掌"),
    ("tiltHead", "歪头卖萌"),
    ("shy", "害羞捂脸"),
    ("typing", "敲键盘"),
    ("yawn", "打哈欠"),
    ("spin", "欢快摇摆"),
]


def _default_motions(product=""):
    """读取指定作品的通用动作底座：魔伊保留完整动作，其余子产物直接调用 工作台/通用模板/basic_motions.json。"""
    base = lib.product_path(product) if product else lib.BASE
    if base.name == "魔伊":
        return lib.read(lib.STUDIO / "motions.json")
    if lib.BASIC_MOTIONS_FILE.is_file():
        return lib.read(lib.BASIC_MOTIONS_FILE)
    return [m for m in lib.read(lib.STUDIO / "motions.json") if m.get("id") in BASIC_MOTION_IDS]


def merged_motions(product=""):
    """合并通用动作模板底座与当前子产物的自定义/覆写动作。"""
    items = list(_default_motions(product))
    index = {str(m.get("id", "")): i for i, m in enumerate(items)}
    target = motions_path(product)
    if target.is_file():
        for m in lib.read(target):
            mid = str(m.get("id", ""))
            if not mid:
                continue
            if mid in index:
                items[index[mid]] = m
            else:
                index[mid] = len(items)
                items.append(m)
    return items


def list_motions_zh(product=""):
    """返回工坊界面所需的全部中文动作列表（通用模板 + 子产物自定义动作）。"""
    items = merged_motions(product)
    result = []
    for m in items:
        mid = str(m.get("id", ""))
        label = str(m.get("label") or mid)
        result.append(dict(id=mid, label=label, seconds=m.get("seconds", 2.0), is_custom=mid.startswith("custom_")))
    return result

# Safe physical bounds and neutral rest value per track
TRACK_SPEC = {
    "y": (-30.0, 26.0, 0.0),
    "sy": (0.86, 1.12, 1.0),
    "sx": (0.88, 1.12, 1.0),
    "tilt": (-24.0, 24.0, 0.0),
    "yaw": (-28.0, 28.0, 0.0),
    "pitch": (-28.0, 22.0, 0.0),
    "roll": (-18.0, 18.0, 0.0),
    "body": (-14.0, 14.0, 0.0),
    "wave": (0.0, 1.0, 0.0),
    "armRight": (0.0, 1.0, 0.0),
    "stride": (-1.0, 1.0, 0.0),
    "sit": (0.0, 1.0, 0.0),
    "nod": (0.0, 1.0, 0.0),
    "bow": (0.0, 1.0, 0.0),
    "eye": (0.05, 1.0, 1.0),
    "mouth": (0.0, 1.0, 0.0),
}

# Semantic local motion primitives (each produces smooth, continuous keyframes)
PRIMITIVES = [
    (
        r"跳|跃|蹦|欢呼|开心|兴奋|庆祝|太好了",
        1.7,
        {
            "y": [[0, 0], [0.14, 5], [0.34, -22], [0.54, 2], [0.74, -18], [0.9, 2], [1, 0]],
            "sy": [[0, 1], [0.14, 0.92], [0.34, 1.05], [0.54, 0.94], [0.74, 1.04], [0.9, 0.96], [1, 1]],
            "wave": [[0, 0], [0.22, 0.95], [0.76, 0.9], [1, 0]],
            "armRight": [[0, 0], [0.22, 0.9], [0.76, 0.85], [1, 0]],
            "mouth": [[0, 0], [0.2, 0.78], [0.75, 0.62], [1, 0]],
        },
    ),
    (
        r"害羞|脸红|捂脸|不好意思|羞|扭捏",
        2.6,
        {
            "yaw": [[0, 0], [0.24, -14], [0.52, 12], [0.78, -9], [1, 0]],
            "pitch": [[0, 0], [0.26, -12], [0.72, -10], [1, 0]],
            "roll": [[0, 0], [0.26, 10], [0.56, -8], [0.8, 6], [1, 0]],
            "wave": [[0, 0], [0.24, 0.68], [0.74, 0.64], [1, 0]],
            "armRight": [[0, 0], [0.26, 0.62], [0.74, 0.58], [1, 0]],
            "eye": [[0, 1], [0.25, 0.28], [0.74, 0.3], [1, 1]],
        },
    ),
    (
        r"招手|挥手|打招呼|再见|拜拜|你好",
        2.1,
        {
            "wave": [[0, 0], [0.22, 0.95], [0.38, 0.58], [0.54, 0.98], [0.7, 0.62], [0.84, 0.9], [1, 0]],
            "roll": [[0, 0], [0.25, -10], [0.78, -9], [1, 0]],
            "tilt": [[0, 0], [0.25, -5], [0.78, -5], [1, 0]],
            "mouth": [[0, 0], [0.24, 0.42], [0.75, 0.35], [1, 0]],
        },
    ),
    (
        r"生气|跺脚|傲娇|哼|不满|鼓气",
        1.9,
        {
            "y": [[0, 0], [0.18, -10], [0.32, 4], [0.52, -8], [0.66, 3], [1, 0]],
            "yaw": [[0, 0], [0.24, 22], [0.74, 20], [1, 0]],
            "body": [[0, 0], [0.24, -8], [0.74, -7], [1, 0]],
            "tilt": [[0, 0], [0.22, -6], [0.55, 5], [1, 0]],
            "sy": [[0, 1], [0.32, 0.93], [0.66, 0.95], [1, 1]],
        },
    ),
    (
        r"鞠躬|感谢|谢谢|抱歉|对不起|行礼",
        1.8,
        {
            "bow": [[0, 0], [0.35, 1.0], [0.68, 1.0], [1, 0]],
            "pitch": [[0, 0], [0.35, -24], [0.68, -24], [1, 0]],
            "y": [[0, 0], [0.35, 10], [0.68, 10], [1, 0]],
            "sy": [[0, 1], [0.35, 0.9], [0.68, 0.9], [1, 1]],
            "eye": [[0, 1], [0.32, 0.14], [0.7, 0.14], [1, 1]],
        },
    ),
    (
        r"伸懒腰|打哈欠|困|累|放松|惬意",
        2.5,
        {
            "sy": [[0, 1], [0.32, 1.09], [0.7, 1.08], [1, 1]],
            "tilt": [[0, 0], [0.32, 7], [0.68, -7], [1, 0]],
            "wave": [[0, 0], [0.32, 0.84], [0.7, 0.84], [1, 0]],
            "armRight": [[0, 0], [0.32, 0.84], [0.7, 0.86], [1, 0]],
            "eye": [[0, 1], [0.28, 0.15], [0.74, 0.15], [1, 1]],
            "mouth": [[0, 0], [0.32, 0.65], [0.64, 0.55], [1, 0]],
        },
    ),
    (
        r"魔杖|施法|魔法|变身|挥舞|剑|攻击",
        2.2,
        {
            "armRight": [[0, 0], [0.22, 0.65], [0.46, 1.0], [0.66, 0.55], [0.82, 0.82], [1, 0]],
            "wave": [[0, 0], [0.3, 0.25], [0.64, 0.42], [1, 0]],
            "body": [[0, 0], [0.28, -8], [0.56, 10], [0.8, -4], [1, 0]],
            "tilt": [[0, 0], [0.28, -6], [0.56, 6], [1, 0]],
            "y": [[0, 0], [0.44, -10], [0.76, 0], [1, 0]],
        },
    ),
    (
        r"歪头|思考|疑惑|好奇|撒娇|卖萌|观察",
        2.2,
        {
            "roll": [[0, 0], [0.28, 16], [0.72, 15], [1, 0]],
            "tilt": [[0, 0], [0.28, 6], [0.72, 6], [1, 0]],
            "yaw": [[0, 0], [0.3, 8], [0.72, 6], [1, 0]],
            "pitch": [[0, 0], [0.3, 6], [0.72, 5], [1, 0]],
            "wave": [[0, 0], [0.3, 0.32], [0.72, 0.3], [1, 0]],
        },
    ),
    (
        r"点头|同意|答应|嗯|了解|明白",
        1.35,
        {
            "nod": [[0, 0], [0.24, 0.85], [0.44, 0.22], [0.66, 0.92], [1, 0]],
            "pitch": [[0, 0], [0.24, -18], [0.44, -4], [0.66, -20], [1, 0]],
            "sy": [[0, 1], [0.24, 0.95], [0.66, 0.94], [1, 1]],
        },
    ),
    (
        r"摇头|拒绝|不要|否定|不行",
        1.35,
        {
            "yaw": [[0, 0], [0.2, -22], [0.42, 22], [0.64, -18], [0.82, 14], [1, 0]],
            "tilt": [[0, 0], [0.2, -4], [0.42, 4], [0.64, -3], [0.82, 2], [1, 0]],
        },
    ),
    (
        r"转圈|摇摆|跳舞|律动|晃|节拍",
        2.4,
        {
            "body": [[0, 0], [0.25, -10], [0.5, 10], [0.75, -10], [1, 0]],
            "tilt": [[0, 0], [0.25, -8], [0.5, 8], [0.75, -8], [1, 0]],
            "y": [[0, 0], [0.12, -8], [0.25, 0], [0.38, -8], [0.5, 0], [0.62, -8], [0.75, 0], [0.88, -6], [1, 0]],
            "wave": [[0, 0], [0.25, 0.78], [0.5, 0.32], [0.75, 0.78], [1, 0]],
            "armRight": [[0, 0], [0.25, 0.32], [0.5, 0.78], [0.75, 0.32], [1, 0]],
        },
    ),
]


def _slug(keyword, motion_id=""):
    if motion_id:
        cleaned = re.sub(r"[^a-zA-Z0-9_-]", "", motion_id)
        if cleaned and cleaned[0].isalpha():
            return cleaned[:32]
    ascii_part = re.sub(r"[^a-zA-Z0-9]+", "_", keyword).strip("_").lower()
    if ascii_part and ascii_part[0].isalpha():
        return ("custom_" + ascii_part)[:32]
    return "custom_" + hashlib.sha1(keyword.encode("utf8")).hexdigest()[:8]


def _sample_linear(points, t):
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t <= t1:
            if t1 <= t0:
                return v1
            u = (t - t0) / (t1 - t0)
            return v0 + (v1 - v0) * u
    return points[-1][1]


def sanitize_motion(raw, fallback_label="自定义动作", motion_id="", loop=False, seconds=None):
    """Validate and enforce smooth, bounded, continuous keyframes."""
    label = str(raw.get("label") or fallback_label).strip()[:24]
    sec = float(seconds if seconds is not None else raw.get("seconds", 2.0))
    sec = round(max(0.6, min(10.0, sec)), 2)
    is_loop = bool(loop if loop is not None else raw.get("loop", False))
    tracks_in = raw.get("tracks") or {}
    clean_tracks = {}
    for channel, points in tracks_in.items():
        if channel not in TRACK_SPEC or not isinstance(points, list) or len(points) < 2:
            continue
        lo, hi, rest = TRACK_SPEC[channel]
        parsed = []
        for pair in points:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                continue
            t = max(0.0, min(1.0, float(pair[0])))
            v = max(lo, min(hi, float(pair[1])))
            parsed.append([round(t, 3), round(v, 3)])
        if len(parsed) < 2:
            continue
        parsed.sort(key=lambda p: p[0])
        # Deduplicate closely spaced timestamps to avoid twitching/jitter
        dedup = []
        for t, v in parsed:
            if dedup and t - dedup[-1][0] < 0.04:
                dedup[-1] = [t, v]
            else:
                dedup.append([t, v])
        if dedup[0][0] > 0.0:
            dedup.insert(0, [0.0, rest])
        if dedup[-1][0] < 1.0:
            dedup.append([1.0, dedup[0][1] if is_loop else rest])
        if not is_loop:
            dedup[0][1] = rest
            dedup[-1][1] = rest
        else:
            dedup[-1][1] = dedup[0][1]
        if len(dedup) >= 2:
            clean_tracks[channel] = dedup
    if not clean_tracks:
        clean_tracks = {
            "roll": [[0.0, 0.0], [0.28, -10.0], [0.72, 10.0], [1.0, 0.0]],
            "wave": [[0.0, 0.0], [0.3, 0.65], [0.7, 0.5], [1.0, 0.0]],
            "y": [[0.0, 0.0], [0.35, -8.0], [0.7, 0.0], [1.0, 0.0]],
        }
    return dict(
        id=_slug(label, motion_id or str(raw.get("id", ""))),
        label=label,
        seconds=sec,
        loop=is_loop,
        tracks=clean_tracks,
    )


def _design_local(keyword, seconds=None, motion_id="", loop=False):
    matched = [item for item in PRIMITIVES if re.search(item[0], keyword, re.I)]
    if not matched:
        matched = [PRIMITIVES[7]]  # Default gentle expressive tilt/sway
    avg_sec = sum(m[1] for m in matched) / len(matched)
    combined = {}
    all_channels = {ch for _, _, tr in matched for ch in tr}
    grid = [0.0, 0.16, 0.32, 0.5, 0.68, 0.84, 1.0]
    for ch in all_channels:
        lo, hi, rest = TRACK_SPEC[ch]
        if len(matched) == 1:
            combined[ch] = matched[0][2][ch]
        else:
            pts = []
            for t in grid:
                vals = [_sample_linear(tr[ch], t) for _, _, tr in matched if ch in tr]
                pts.append([t, sum(vals) / len(vals)])
            combined[ch] = pts
    return sanitize_motion(
        dict(label=keyword, seconds=seconds or avg_sec, loop=loop, tracks=combined),
        fallback_label=keyword,
        motion_id=motion_id,
        loop=loop,
        seconds=seconds,
    )


def design_motion(keyword, seconds=None, motion_id="", loop=False, tier="free", allow_fallback=True):
    """Generate a smooth keyframe motion from a user keyword (local free or VIP online API)."""
    keyword = (keyword or "").strip()
    if not keyword:
        raise ValueError("请输入动作关键词，例如：害羞捂脸、转圈欢呼、挥舞魔杖")

    st = online.status()
    use_api = tier == "paid" and st["enabled"] and st["configured"] and st["key_present"]
    if use_api:
        prompt = (
            f"请为 2D Q 版桌宠设计一个自然、连续、无抽搐的动作关键帧曲线，动作关键词：「{keyword}」，"
            f"时长约 {seconds or 2.0} 秒，是否循环：{'是' if loop else '否'}。\n"
            "可用轨道及范围：y(-30~26), sy(0.86~1.12,默认1), sx(0.88~1.12,默认1), tilt(-24~24), "
            "yaw(-28~28), pitch(-28~22), roll(-18~18), body(-14~14), wave(0~1), armRight(0~1), "
            "sit(0~1), nod(0~1), bow(0~1), eye(0.05~1,默认1), mouth(0~1)。\n"
            "严格返回 JSON 对象：{\"label\": \"动作名\", \"seconds\": 2.0, \"loop\": false, "
            "\"tracks\": {\"wave\": [[0,0],[0.3,0.9],[0.7,0.7],[1,0]]}}，不要输出解释。"
        )
        try:
            raw_text = online.request_text(prompt, task="dialogue").strip()
            s, e = raw_text.find("{"), raw_text.rfind("}")
            if s >= 0 and e > s:
                parsed = json.loads(raw_text[s:e + 1])
                motion = sanitize_motion(parsed, fallback_label=keyword, motion_id=motion_id, loop=loop, seconds=seconds)
                return dict(motion=motion, provider="online-api")
        except Exception:
            if not allow_fallback:
                raise
    elif tier == "paid" and not allow_fallback:
        raise ValueError("VIP 云端模型未启用，请先在「VIP 版」中配置。")

    motion = _design_local(keyword, seconds=seconds, motion_id=motion_id, loop=loop)
    return dict(motion=motion, provider="local-motion-composer")


def motions_path(product=""):
    base = lib.product_path(product) if product else lib.BASE
    return base / "场景/motions.json"


def list_custom_motions(product=""):
    """Return user-designed special motions (id starting with custom_) for a product."""
    target = motions_path(product)
    if not target.is_file():
        return []
    return [m for m in lib.read(target) if str(m.get("id", "")).startswith("custom_")]


def delete_motion(motion_id, product=""):
    """Delete a user-designed custom special motion from 场景/motions.json."""
    if not str(motion_id).startswith("custom_"):
        raise ValueError("只能删除自定义特殊动作，基础动作不可删除。")
    target = motions_path(product)
    if not target.is_file():
        raise FileNotFoundError(target)
    items = lib.read(target)
    kept = [m for m in items if m.get("id") != motion_id]
    if len(kept) == len(items):
        raise ValueError("未找到自定义动作：" + str(motion_id))
    lib.write(target, kept)
    return dict(removed=motion_id, remaining_custom=len([m for m in kept if str(m.get("id", "")).startswith("custom_")]))


def save_motion(motion, product=""):
    """将自定义动作增量写入子产物的 场景/motions.json（不重复复制通用基础模板）。"""
    base = lib.product_path(product) if product else lib.BASE
    target = motions_path(product)
    items = lib.read(target) if target.is_file() else ([] if base.name != "魔伊" else _default_motions(product))
    mid = str(motion.get("id", ""))
    replaced = False
    for i, existing in enumerate(items):
        if existing.get("id") == mid:
            items[i] = motion
            replaced = True
            break
    if not replaced:
        if mid.startswith("custom_") and not lib.is_dev_mode():
            custom_count = sum(1 for m in items if str(m.get("id", "")).startswith("custom_"))
            if custom_count >= MAX_SPECIAL_MOTIONS:
                raise ValueError(
                    f"除通用基础动作外，每个角色最多设计 {MAX_SPECIAL_MOTIONS} 个特殊动作。"
                    "请先删除一个已有自定义动作后再新增。"
                )
        items.append(motion)
    lib.write(target, items)
    custom_total = sum(1 for m in items if str(m.get("id", "")).startswith("custom_"))
    return dict(path=str(target), motion=motion, total=len(merged_motions(product)), custom_count=custom_total, custom_limit=MAX_SPECIAL_MOTIONS)
