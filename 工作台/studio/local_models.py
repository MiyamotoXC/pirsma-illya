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


def _prepare_chibi_canvas(source, target_size=(896, 1152)):
    """将参考立绘预处理为魔伊同款 3 头身 Q 版图生图白底画布（羽化衔接保色）。"""
    from PIL import Image, ImageFilter, ImageOps

    cw, ch = target_size
    with Image.open(source) as raw:
        im = raw.convert("RGBA")
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    bw, bh = im.size
    canvas = Image.new("RGB", (cw, ch), "white")

    # 本身已经是 Q 版比例时直接居中缩放
    if bw / max(bh, 1) >= 0.56:
        fit = ImageOps.contain(im, (int(cw * 0.84), int(ch * 0.88)))
        canvas.paste(fit, ((cw - fit.width) // 2, (ch - fit.height) // 2), fit)
        return canvas, 0.42

    # 常规立绘：羽化拆分头身并重组为 3 头身 Q 版骨架
    head_cut = min(bh, int(bh * 0.24))
    body_start = max(0, int(bh * 0.19))
    head = im.crop((0, 0, bw, head_cut))
    body = im.crop((0, body_start, bw, bh))

    head_fit = ImageOps.contain(head, (int(cw * 0.68), int(ch * 0.36)))
    body_h = int(ch * 0.52)
    body_w = min(int(cw * 0.78), max(int(cw * 0.34), int(body.width * (body_h / max(body.height, 1)) * 1.15)))
    body_fit = body.resize((body_w, body_h), Image.Resampling.LANCZOS)

    h_alpha = head_fit.getchannel("A").copy()
    hw, hh = head_fit.size
    fade_h = max(16, hh // 6)
    px = h_alpha.load()
    for y in range(hh - fade_h, hh):
        factor = max(0.0, (hh - 1 - y) / max(fade_h, 1))
        for x in range(hw):
            px[x, y] = int(px[x, y] * factor)
    h_alpha = h_alpha.filter(ImageFilter.GaussianBlur(2.0))

    head_y = int(ch * 0.06)
    body_y = head_y + hh - int(ch * 0.05)
    if body_y + body_fit.height > int(ch * 0.95):
        body_y = int(ch * 0.95) - body_fit.height

    canvas.paste(body_fit, ((cw - body_fit.width) // 2, body_y), body_fit)
    canvas.paste(head_fit, ((cw - head_fit.width) // 2, head_y), h_alpha)
    return canvas, 0.62


def _draw_chibi_sdxl(prompt, target, source=None):
    """使用本地 Animagine XL 4.0 生成魔伊标准高清 2D 赛璐璐 Q 版立绘（896x1152）。"""
    import torch
    from diffusers import (
        EulerAncestralDiscreteScheduler,
        StableDiffusionXLImg2ImgPipeline,
        StableDiffusionXLPipeline,
    )

    xl_dir = MODELS / "animagine-xl-4.0"
    if not (xl_dir / "model_index.json").is_file():
        raise FileNotFoundError("未找到本地高质量 Q 版底模：工作台/模型/animagine-xl-4.0")
    cuda = torch.cuda.is_available()
    dtype = torch.float16 if cuda else torch.float32
    use_img2img = bool(source) and os.environ.get("PET_CHIBI_USE_REF_IMG", "1") == "1"
    cls = StableDiffusionXLImg2ImgPipeline if use_img2img else StableDiffusionXLPipeline

    pipe = cls.from_pretrained(
        str(xl_dir),
        local_files_only=True,
        dtype=dtype,
        use_safetensors=True,
    )
    pipe.scheduler = EulerAncestralDiscreteScheduler.from_config(pipe.scheduler.config)

    lora_path = _find_chibi_lora()
    if lora_path is not None:
        scale = float(os.environ.get("PET_CHIBI_LORA_SCALE", "0.65") or "0.65")
        pipe.load_lora_weights(str(lora_path.parent), weight_name=lora_path.name)
        pipe.fuse_lora(lora_scale=scale)

    if cuda:
        pipe.enable_model_cpu_offload()
        pipe.enable_attention_slicing()
        pipe.vae.enable_tiling()

    # 严格控制总 token 数在 CLIP 77 上限以内，保证细线赛璐璐、纯白底与官方审美标签完整生效不截断
    trigger = os.environ.get("PET_CHIBI_TRIGGER", "").strip()
    prefix = (trigger + ", ") if trigger else ""
    full_prompt = (
        prefix
        + prompt
        + ", chibi, full body, standing, facing viewer, smile, blush, "
        + "detailed eyes, shiny hair, white background, simple background, "
        + "newest, masterpiece, high score, great score, absurdres"
    )
    neg = (
        "lowres, bad anatomy, bad hands, worst quality, low quality, low score, bad score, average score, "
        "blurry, 3d, realistic, thick outline, bold lineart, flat color, minimalist, simple eyes, rubber strap, "
        "sticker, white border, frame, shadow, complex background, text, watermark, cropped, multiple views"
    )

    seed = int(os.environ.get("PET_CHIBI_SEED", "77") or "77")
    generator = torch.Generator("cpu").manual_seed(seed)
    options = dict(
        prompt=full_prompt,
        negative_prompt=neg,
        num_inference_steps=30,
        guidance_scale=6.0,
        generator=generator,
    )
    if use_img2img:
        canvas, default_strength = _prepare_chibi_canvas(source, target_size=(896, 1152))
        env_str = os.environ.get("PET_CHIBI_STRENGTH", "").strip()
        strength = float(env_str) if env_str else default_strength
        options.update(image=canvas, strength=max(0.25, min(0.85, strength)))
    else:
        options.update(width=896, height=1152)

    result = pipe(**options)
    result.images[0].save(target)


def draw(prompt, target, source=None, chibi_mode=False):
    import torch
    from PIL import Image, ImageOps
    from diffusers import StableDiffusionImg2ImgPipeline, StableDiffusionPipeline

    torch.set_num_threads(6)
    # Q 版立绘统一使用本地高质量 Animagine XL 4.0（魔伊级 2D 精细赛璐璐标准）
    if chibi_mode:
        _draw_chibi_sdxl(prompt, target, source=source)
        return

    cuda = torch.cuda.is_available()
    cls = StableDiffusionImg2ImgPipeline if source else StableDiffusionPipeline
    pipe = cls.from_pretrained(
        str(MODELS / "dreamshaper-8"),
        local_files_only=True,
        use_safetensors=True,
        variant="fp16",
        dtype=torch.float16 if cuda else torch.float32,
        safety_checker=None,
        requires_safety_checker=False,
    )
    if cuda:
        pipe.to("cuda")

    options = dict(
        prompt=prompt,
        negative_prompt="cropped, duplicate, watermark, text, blurry, extra limbs",
        num_inference_steps=24,
        guidance_scale=7,
    )

    if source:
        with Image.open(source) as img:
            portrait = ImageOps.contain(img.convert("RGBA"), (480, 608))
        canvas = Image.new("RGB", (512, 640), "white")
        canvas.paste(portrait, ((512 - portrait.width) // 2, (640 - portrait.height) // 2), portrait)
        options.update(image=canvas, strength=0.58)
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
