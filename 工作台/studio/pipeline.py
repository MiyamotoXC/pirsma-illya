"""One-click desktop pet generation workflow (local-first Free tier + optional Paid API routing).

Supports both:
- Reference mode: supply local portrait image and/or reference voice audio.
- Zero-asset mode: supply only character name/work; generates portrait, cutout, rig, lines, and package.

All stages are recorded in 制作草稿/<role>.workflow.json for resumable execution.
"""
import argparse
import json
import math
import struct
import tempfile
import time
import wave
from pathlib import Path

import library as lib
import online
import providers as api

TIERS = ("free", "paid")

DEFAULT_SCENES = (
    ("startup", "你好呀，今天也一起加油吧！", "こんにちは、今日も一緒に頑張ろうね！"),
    ("tap", "嗯？找我有什么事吗？", "ん？何か用かな？"),
    ("morning", "早上好，新的一天开始啦！", "おはよう、新しい一日の始まりだよ！"),
    ("noon", "中午好，记得好好吃饭休息哦。", "こんにちは、ちゃんとお昼ごはん食べて休んでね。"),
    ("evening", "晚上好，今天辛苦啦。", "こんばんは、今日もお疲れさま。"),
    ("goodnight", "晚安，祝你做个好梦。", "おやすみ、いい夢を見てね。"),
    ("birthday", "生日快乐！今天是特别的一天呢！", "お誕生日おめでとう！今日は特別な一日だね！"),
)


def tier_capabilities(tier="free"):
    """Return active capability routing table for the requested tier."""
    if tier not in TIERS:
        raise ValueError("tier 必须为 free 或 paid")
    st = online.status()
    paid_ready = tier == "paid" and st["enabled"] and st["configured"] and st["key_present"]
    return dict(
        tier=tier,
        paid_ready=paid_ready,
        online_status=st,
        routes=dict(
            dialogue="online-api" if paid_ready else "local-template",
            translation="online-api" if paid_ready else "local-qwen3.5",
            image="local-dreamshaper8",
            cutout="local-u2netp",
            rig="local-auto-landmarks+rig",
            tts="local-qwen3-tts",
            asr="local-whisper",
        ),
    )


def _has_transparency(path):
    """Check whether an image already has meaningful transparent background pixels."""
    try:
        from PIL import Image
        import numpy as np
        im = Image.open(path).convert("RGBA")
        alpha = np.asarray(im)[:, :, 3]
        return float((alpha < 16).mean()) >= 0.12
    except Exception:
        return False


def _make_placeholder_wav(path, freq=660.0, seconds=1.2, rate=44100):
    """Create a gentle chime WAV so zero-audio runs still produce a valid, testable pet package."""
    total = int(rate * seconds)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        frames = bytearray()
        for i in range(total):
            t = i / rate
            env = math.sin(min(1.0, t / 0.04) * math.pi * 0.5) * math.exp(-t * 2.8)
            sample = 0.28 * env * (math.sin(2 * math.pi * freq * t) + 0.35 * math.sin(2 * math.pi * freq * 1.5 * t))
            val = max(-32767, min(32767, int(sample * 32767)))
            frames += struct.pack("<h", val)
        wav.writeframes(bytes(frames))


def _generate_dialogue_lines(name, work, persona, tier, allow_fallback=True):
    """Generate (scene, zh_subtitle, jp_line) tuples using paid API when enabled, else local template."""
    caps = tier_capabilities(tier)
    if caps["paid_ready"]:
        prompt = (
            f"请为桌面宠物角色「{name}」（作品：{work or '原创'}，性格：{persona or '元气友善'}）"
            "编写 7 句简短日常台词，分别对应场景：startup, tap, morning, noon, evening, goodnight, birthday。"
            "严格返回 JSON 数组，每项包含 scene, text(简体中文), japanese(自然日语) 三个字段，不要输出其他解释。"
        )
        try:
            raw = online.request_text(prompt, task="dialogue").strip()
            start, end = raw.find("["), raw.rfind("]")
            if start >= 0 and end > start:
                items = json.loads(raw[start:end + 1])
                parsed = []
                for item in items:
                    sc = str(item.get("scene", "")).strip()
                    zh = str(item.get("text", "")).strip()
                    jp = str(item.get("japanese", "")).strip()
                    if sc in lib.SCENES and zh and jp:
                        parsed.append((sc, zh, jp))
                if parsed:
                    return parsed, "online-api"
        except Exception:
            if not allow_fallback:
                raise
    elif tier == "paid" and not allow_fallback:
        raise ValueError("已选择 paid 模式，但在线模型未启用或未配置完整（请先在工作台「在线模型」中配置）。")

    lines = []
    for sc, zh, jp in DEFAULT_SCENES:
        if sc == "startup" and name:
            zh = f"你好呀，我是{name}，今天也一起加油吧！"
        lines.append((sc, zh, jp))
    return lines, "local-template"


def _workflow_file(role):
    return lib.DRAFTS / f"{lib.role_id(role)}.workflow.json"


def _load_state(role, base_meta):
    path = _workflow_file(role)
    if path.is_file():
        state = lib.read(path)
        state.update(base_meta)
        state.setdefault("stages", {})
        return state
    return dict(base_meta, stages={})


def _save_state(role, state):
    lib.write(_workflow_file(role), state)


def run_workflow(
    product,
    role,
    name,
    work="",
    persona="",
    tier="free",
    image_path="",
    voice_ref="",
    voice_ref_text="",
    prompt="",
    skip_rig=False,
    skip_verify=False,
    allow_fallback=True,
    force=False,
):
    """Execute the end-to-end one-click desktop pet generation pipeline."""
    if tier not in TIERS:
        raise ValueError("tier 必须为 free 或 paid")
    role = lib.role_id(role)
    caps = tier_capabilities(tier)
    if tier == "paid" and not caps["paid_ready"] and not allow_fallback:
        raise ValueError("paid 模式需要先启用并配置在线模型，或开启 allow_fallback=True 自动回退到本地免费模型。")

    # Stage 1: Product & Character Init
    t0 = time.monotonic()
    target_dir = lib.product_path(product)
    if not target_dir.exists():
        lib.create_product(product)
    lib.switch_product(product)
    lib.assert_single_role_allowed(role)
    lib.update(role, name=name, work=work)

    state = _load_state(role, dict(
        product=product, role=role, name=name, work=work, persona=persona,
        tier=tier, paid_ready=caps["paid_ready"],
    ))
    stages = state["stages"]
    stages["init"] = dict(status="done", provider="local", seconds=round(time.monotonic() - t0, 2),
                          detail=str(lib.BASE))
    _save_state(role, state)

    def stage_done(key):
        return (not force) and stages.get(key, {}).get("status") == "done"

    # Stage 2: Portrait (Import or Local Generate + Auto Cutout)
    if not stage_done("portrait"):
        t = time.monotonic()
        if image_path:
            src = Path(image_path).resolve()
            if not src.is_file():
                raise FileNotFoundError(src)
            rel = lib.import_picture(src, [name], "参考立绘")
            provider = "user-image"
        else:
            gen_prompt = prompt or (
                f"chibi anime full body standing character portrait of {name} ({work or 'original'}), "
                "front view, arms slightly apart, clean white background, crisp lineart, game sprite"
            )
            rel = api.local_picture(role, gen_prompt)
            provider = caps["routes"]["image"]

        img_file = lib.inside(lib.ROOT, rel)
        if not _has_transparency(img_file):
            rel = lib.extract_portrait(role, rel)
            provider += "+local-u2netp"
        lib.update(role, image=rel)
        stages["portrait"] = dict(status="done", provider=provider,
                                  seconds=round(time.monotonic() - t, 2), detail=rel)
        _save_state(role, state)

    # Stage 3: Live2D Auto Rig
    if not skip_rig and not stage_done("rig"):
        t = time.monotonic()
        try:
            rig_res = lib.auto_rig(role)
            stages["rig"] = dict(status="done", provider=caps["routes"]["rig"],
                                 seconds=round(time.monotonic() - t, 2), detail=rig_res["model"])
        except Exception as exc:
            # Graceful fallback: static transparent portrait still runs in desktop pet
            stages["rig"] = dict(status="fallback_static", provider=caps["routes"]["rig"],
                                 seconds=round(time.monotonic() - t, 2), detail=str(exc))
        _save_state(role, state)

    # Stage 4: Dialogue & Voice Pack
    if not stage_done("voice"):
        t = time.monotonic()
        lines, text_provider = _generate_dialogue_lines(name, work, persona, tier, allow_fallback=allow_fallback)
        added = 0
        if voice_ref:
            ref_path = Path(voice_ref).resolve()
            if not ref_path.is_file():
                raise FileNotFoundError(ref_path)
            voice_provider = caps["routes"]["tts"]
            for sc, zh, jp in lines:
                api.synth(role, str(ref_path), jp, zh, scene=sc, ref_text=voice_ref_text, backend="qwen-local")
                added += 1
        else:
            voice_provider = "placeholder-chime"
            with tempfile.TemporaryDirectory() as td:
                for idx, (sc, zh, jp) in enumerate(lines):
                    wav_path = Path(td) / f"{sc}.wav"
                    _make_placeholder_wav(wav_path, freq=520.0 + idx * 45.0)
                    lib.add_voice(role, wav_path, zh, scene=sc, japanese=jp, origin="占位提示音")
                    added += 1
        stages["voice"] = dict(
            status="done",
            provider=f"{text_provider}+{voice_provider}",
            seconds=round(time.monotonic() - t, 2),
            detail=f"{added} lines ({voice_provider})",
        )
        _save_state(role, state)

    # Stage 5: Publish Package
    t = time.monotonic()
    version = lib.publish(role)
    stages["publish"] = dict(status="done", provider="local",
                             seconds=round(time.monotonic() - t, 2), detail=version)
    _save_state(role, state)

    # Stage 6: Verify Product Exe
    verify_result = None
    if not skip_verify:
        t = time.monotonic()
        has_model = bool(lib.draft(role).get("model"))
        verify_result = lib.verify_product(role=role if has_model else "", product=product)
        stages["verify"] = dict(
            status="done" if verify_result["ok"] else "failed",
            provider="local-exe-test",
            seconds=round(time.monotonic() - t, 2),
            detail=verify_result,
        )
        _save_state(role, state)

    state["output"] = dict(
        product=product,
        role=role,
        version=version,
        exe=str((lib.BASE / "桌宠.exe").resolve()),
        verified=bool(verify_result["ok"]) if verify_result is not None else None,
        workflow_file=str(_workflow_file(role).resolve()),
    )
    _save_state(role, state)
    return state


def main():
    parser = argparse.ArgumentParser(description="一键生成桌面宠物工作流（支持免费本地 / 付费 API 路由）")
    parser.add_argument("--product", required=True, help="产品名称（不存在时自动创建）")
    parser.add_argument("--role", required=True, help="角色 ID（小写字母开头）")
    parser.add_argument("--name", required=True, help="角色显示名称")
    parser.add_argument("--work", default="", help="所属作品名称")
    parser.add_argument("--persona", default="", help="角色性格描述")
    parser.add_argument("--tier", choices=TIERS, default="free", help="free=纯本地免费模型，paid=允许使用已配置在线 API")
    parser.add_argument("--image", default="", help="可选：本地立绘/参考图路径（留空则自动本地生图）")
    parser.add_argument("--voice-ref", default="", help="可选：本地参考音频路径（留空则生成占位提示音）")
    parser.add_argument("--voice-ref-text", default="", help="可选：参考音频对应的日语文本")
    parser.add_argument("--prompt", default="", help="可选：自定义生图英文提示词")
    parser.add_argument("--skip-rig", action="store_true", help="跳过自动 Live2D 绑定")
    parser.add_argument("--skip-verify", action="store_true", help="跳过发布后自动验收")
    parser.add_argument("--no-fallback", action="store_true", help="paid 模式不可用时不回退到本地模型，直接报错")
    parser.add_argument("--force", action="store_true", help="忽略已完成阶段，从头重新生成")
    args = parser.parse_args()
    result = run_workflow(
        product=args.product,
        role=args.role,
        name=args.name,
        work=args.work,
        persona=args.persona,
        tier=args.tier,
        image_path=args.image,
        voice_ref=args.voice_ref,
        voice_ref_text=args.voice_ref_text,
        prompt=args.prompt,
        skip_rig=args.skip_rig,
        skip_verify=args.skip_verify,
        allow_fallback=not args.no_fallback,
        force=args.force,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
