"""Local image segmentation for a user-selected rectangle."""
import argparse
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageChops, ImageDraw, ImageFilter


def cutout(source, target, box=None, outline=None):
    with Image.open(source) as im:
        image = im.convert("RGBA")
    if box:
        left, top, right, bottom = box
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
            raise ValueError("选区超出图片范围")
        image = image.crop(tuple(round(v * s) for v, s in zip(box, image.size * 2)))
    alpha = image.getchannel("A")
    if outline:
        if len(outline) < 3 or any(not (0 <= x <= 1 and 0 <= y <= 1) for x,y in outline):
            raise ValueError("需要至少三个有效轮廓点")
        mask = Image.new("L",image.size)
        ImageDraw.Draw(mask).polygon([(x*(image.width-1),y*(image.height-1)) for x,y in outline],fill=255)
        alpha = ImageChops.multiply(alpha,mask.filter(ImageFilter.GaussianBlur(.65)))
        image.putalpha(alpha)
    elif alpha.getextrema() == (255, 255):
        weights = Path(__file__).resolve().parents[1] / "模型/u2netp.onnx"
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        session = ort.InferenceSession(weights.read_bytes(), options, providers=["CPUExecutionProvider"])
        rgb = np.asarray(image.convert("RGB").resize((320, 320), Image.Resampling.LANCZOS), dtype=np.float32)
        rgb /= max(1.0, rgb.max())
        rgb = (rgb - np.array([.485, .456, .406], dtype=np.float32)) / np.array([.229, .224, .225], dtype=np.float32)
        mask = session.run(None, {session.get_inputs()[0].name: rgb.transpose(2, 0, 1)[None]})[0][0, 0]
        lo, hi = float(mask.min()), float(mask.max())
        if hi - lo < .03:
            raise ValueError("选区里没有识别到清晰人物")
        mask = np.clip(((mask - lo) / (hi - lo) - .12) / .8, 0, 1)
        alpha = Image.fromarray((mask * 255).astype("uint8")).resize(image.size, Image.Resampling.LANCZOS)
        image.putalpha(ImageChops.multiply(image.getchannel("A"), alpha))
    bounds = alpha.point(lambda value: 255 if value > 30 else 0).getbbox()
    if bounds is None:
        raise ValueError("选区里没有可见人物")
    image.crop(bounds).save(target, "PNG")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("target")
    parser.add_argument("box", nargs="*", type=float)
    parser.add_argument("--outline",type=json.loads)
    args = parser.parse_args()
    cutout(args.source, args.target, args.box, args.outline)
