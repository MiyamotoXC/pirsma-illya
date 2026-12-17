"""Offline inference workers. Each exits after one request to release VRAM."""
import os
from pathlib import Path
import sys

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
MODELS = Path(__file__).resolve().parents[1] / "模型"

# 确保 .engine 推理环境优先使用其匹配的底座 site-packages，不被 .runtime 中旧版 huggingface_hub 遮蔽
if ".engine" in sys.executable.lower():
    sys.path[:] = [p for p in sys.path if ".runtime" not in p.lower()] + [p for p in sys.path if ".runtime" in p.lower()]


def recognize(source):
    from faster_whisper import WhisperModel
    model = WhisperModel(str(MODELS / "whisper-large-v3-turbo"), device="cpu",
                         compute_type="int8", cpu_threads=6, local_files_only=True)
    parts, _ = model.transcribe(source, language="ja", beam_size=5, condition_on_previous_text=False)
    text = "".join(part.text for part in parts).strip()
    if not text:
        raise ValueError("没有识别到日语台词")
    return text


def translate(text):
    import torch
    from transformers import AutoTokenizer, Qwen3_5ForConditionalGeneration
    torch.set_num_threads(6)
    path = MODELS / "Qwen3.5-0.8B"
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = Qwen3_5ForConditionalGeneration.from_pretrained(path, local_files_only=True,
            dtype=torch.float32, device_map="cpu").eval()
    messages = [{"role":"system","content":"把中文台词翻译成自然的日语口语。只输出日语译文。"},
                {"role":"user","content":text}]
    prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                           enable_thinking=False)
    inputs = tokenizer(prompt, return_tensors="pt")
    with torch.inference_mode():
        result = model.generate(**inputs, max_new_tokens=128, do_sample=False)
    return tokenizer.decode(result[0, inputs.input_ids.shape[1]:], skip_special_tokens=True).strip()


def _find_chibi_lora():
    """查找本地 Q 版 LoRA 权重文件（优先环境变量，其次 工作台/模型/loras 目录首个 safetensors）。"""
    env_lora = os.environ.get("PET_CHIBI_LORA", "").strip()
    lora_dir = MODELS / "loras"
    if env_lora:
        p = Path(env_lora)
        if not p.is_absolute():
            p = lora_dir / env_lora
        if p.is_file():
            return p
    if lora_dir.is_dir():
        files = sorted(lora_dir.glob("*.safetensors"))
        if files:
            return files[0]
    return None


def _prepare_chibi_canvas(source):
    """将参考立绘预处理为适合魔伊风格 2.5 头身 Q 版图生图的 512x640 白底画布（羽化衔接保色）。"""
    from PIL import Image, ImageFilter, ImageOps

    with Image.open(source) as raw:
        im = raw.convert("RGBA")
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    bw, bh = im.size
    canvas = Image.new("RGB", (512, 640), "white")

    # 本身已经是 Q 版比例时直接居中缩放
    if bw / max(bh, 1) >= 0.56:
        fit = ImageOps.contain(im, (430, 560))
        canvas.paste(fit, ((512 - fit.width) // 2, (640 - fit.height) // 2), fit)
        return canvas, 0.38

    # 常规 6~7 头身立绘：羽化拆分头身，重组为 2.5 头身 Q 版骨架，低去噪强度保发色/瞳色/服饰
    head_cut = min(bh, int(bh * 0.24))
    body_start = max(0, int(bh * 0.19))
    head = im.crop((0, 0, bw, head_cut))
    body = im.crop((0, body_start, bw, bh))

    head_fit = ImageOps.contain(head, (380, 255))
    body_h = 290
    body_w = min(400, max(180, int(body.width * (body_h / max(body.height, 1)) * 1.18)))
    body_fit = body.resize((body_w, body_h), Image.Resampling.LANCZOS)

    # 给头部下沿做柔和渐隐羽化，避免颈部硬切缝
    h_alpha = head_fit.getchannel("A").copy()
    hw, hh = head_fit.size
    fade_h = max(12, hh // 6)
    px = h_alpha.load()
    for y in range(hh - fade_h, hh):
        factor = max(0.0, (hh - 1 - y) / max(fade_h, 1))
        for x in range(hw):
            px[x, y] = int(px[x, y] * factor)
    h_alpha = h_alpha.filter(ImageFilter.GaussianBlur(1.5))

    head_y = 56
    body_y = head_y + hh - 38
    if body_y + body_fit.height > 602:
        body_y = 602 - body_fit.height

    canvas.paste(body_fit, ((512 - body_fit.width) // 2, body_y), body_fit)
    canvas.paste(head_fit, ((512 - head_fit.width) // 2, head_y), h_alpha)
    return canvas, 0.44


def draw(prompt, target, source=None, chibi_mode=False):
    import torch
    from PIL import Image, ImageOps
    from diffusers import StableDiffusionImg2ImgPipeline, StableDiffusionPipeline

    torch.set_num_threads(6)
    cuda = torch.cuda.is_available()
    cls = StableDiffusionImg2ImgPipeline if source else StableDiffusionPipeline
    pipe = cls.from_pretrained(
        str(MODELS / "dreamshaper-8"),
        local_files_only=True,
        use_safetensors=True,
        variant="fp16",
        torch_dtype=torch.float16 if cuda else torch.float32,
        safety_checker=None,
        requires_safety_checker=False,
    )
    if chibi_mode:
        lora_path = _find_chibi_lora()
        if lora_path is not None:
            scale = float(os.environ.get("PET_CHIBI_LORA_SCALE", "0.8") or "0.8")
            pipe.load_lora_weights(str(lora_path.parent), weight_name=lora_path.name)
            pipe.fuse_lora(lora_scale=scale)
    if cuda:
        pipe.to("cuda")

    if chibi_mode:
        trigger = os.environ.get("PET_CHIBI_TRIGGER", "").strip()
        prefix = (trigger + ", ") if trigger else ""
        full_prompt = (
            prefix
            + "(chibi:1.35), (2.5 head tall:1.25), full body standing, front view, "
            + "cute anime cel shaded illustration, clean crisp lineart, big glossy anime eyes, "
            + "arms slightly apart, pure white background, solo, official game sprite, "
            + prompt
        )
        neg = (
            "realistic, 3d, tall body, long legs, cropped, half body, upper body, "
            "multiple views, duplicate, watermark, text, blurry, extra limbs, bad hands, "
            "complex background, drop shadow, border, frame"
        )
        options = dict(prompt=full_prompt, negative_prompt=neg, num_inference_steps=28, guidance_scale=7.5)
    else:
        options = dict(
            prompt=prompt,
            negative_prompt="cropped, duplicate, watermark, text, blurry, extra limbs",
            num_inference_steps=24,
            guidance_scale=7,
        )

    if source:
        if chibi_mode:
            canvas, strength = _prepare_chibi_canvas(source)
        else:
            with Image.open(source) as img:
                portrait = ImageOps.contain(img.convert("RGBA"), (480, 608))
            canvas = Image.new("RGB", (512, 640), "white")
            canvas.paste(portrait, ((512 - portrait.width) // 2, (640 - portrait.height) // 2), portrait)
            strength = 0.58
        options.update(image=canvas, strength=strength)
    else:
        options.update(width=512, height=640)

    generator = torch.Generator("cuda" if cuda else "cpu").manual_seed(42)
    options["generator"] = generator
    result = pipe(**options)
    result.images[0].save(target)


if __name__ == "__main__":
    mode, value, output, *args = sys.argv[1:]
    if mode == "draw":
        draw(value, output, *args, chibi_mode=False)
    elif mode == "chibi":
        draw(value, output, *args, chibi_mode=True)
    else:
        run = {"translate": translate, "recognize": recognize}[mode]
        Path(output).write_text(run(value), "utf8")
