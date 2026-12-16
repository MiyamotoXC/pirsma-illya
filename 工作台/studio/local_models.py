"""Offline inference workers. Each exits after one request to release VRAM."""
import os
from pathlib import Path
import sys

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
MODELS = Path(__file__).resolve().parents[1] / "模型"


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


def draw(prompt, target, source=None):
    import torch
    from PIL import Image, ImageOps
    from diffusers import StableDiffusionImg2ImgPipeline, StableDiffusionPipeline
    torch.set_num_threads(6)
    cuda = torch.cuda.is_available()
    cls = StableDiffusionImg2ImgPipeline if source else StableDiffusionPipeline
    pipe = cls.from_pretrained(str(MODELS / "dreamshaper-8"), local_files_only=True,
            use_safetensors=True, variant="fp16", torch_dtype=torch.float16 if cuda else torch.float32)
    if cuda:
        pipe.enable_model_cpu_offload()
    options = dict(prompt=prompt, negative_prompt="cropped, duplicate, watermark, text, blurry, extra limbs",
                   num_inference_steps=24, guidance_scale=7)
    if source:
        with Image.open(source) as img:
            portrait = ImageOps.contain(img.convert("RGBA"), (480, 608))
        canvas = Image.new("RGB", (512, 640), "white")
        canvas.paste(portrait, ((512-portrait.width)//2, (640-portrait.height)//2), portrait)
        options.update(image=canvas, strength=.58)
    else:
        options.update(width=512, height=640)
    result = pipe(**options)
    if result.nsfw_content_detected and result.nsfw_content_detected[0]:
        raise ValueError("图像未通过模型检查，请调整提示词")
    result.images[0].save(target)


if __name__ == "__main__":
    mode, value, output, *args = sys.argv[1:]
    if mode == "draw":
        draw(value, output, *args)
    else:
        run = {"translate": translate, "recognize": recognize}[mode]
        Path(output).write_text(run(value), "utf8")
