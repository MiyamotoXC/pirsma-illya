"""Offline Japanese synthesis, X-vector reference conditioning; output goes through add_voice."""
import os
import tempfile
from emotion import plan, render_line
import sys
from pathlib import Path
os.environ["HF_HUB_OFFLINE"]="1"
os.environ["TRANSFORMERS_OFFLINE"]="1"
os.environ["TOKENIZERS_PARALLELISM"]="false"
def load_torch():
    # Use the CUDA wheels from the image environment, keeping TTS's transformers version.
    cfg = Path(__file__).resolve().parents[2] / ".engine/pyvenv.cfg"
    if cfg.exists():
        settings = dict(line.split(" = ", 1) for line in cfg.read_text("utf8").splitlines() if " = " in line)
        packages = Path(settings["home"]) / "Lib/site-packages"
        if (packages / "torch/lib/torch_cuda.dll").exists():
            sys.path.insert(0, str(packages))
            try:
                import torch, torchaudio, torchvision
            finally:
                sys.path.pop(0)

load_torch()
import torch
import soundfile as sf
from qwen_tts import Qwen3TTSModel

def main():
    ref,text,out,scene,subtitle,transcript=(sys.argv[1:]+["","",""])[:6]
    sentences=plan(text,scene,subtitle,sys.argv[7] if len(sys.argv)>7 else "")
    weights=Path(__file__).resolve().parents[1]/"模型/qwen-tts"
    cuda=torch.cuda.is_available()
    torch.set_num_threads(min(8,os.cpu_count() or 4))
    model=Qwen3TTSModel.from_pretrained(str(weights),device_map="cuda:0" if cuda else "cpu",
        dtype=torch.bfloat16 if cuda and torch.cuda.is_bf16_supported() else torch.float32,
        attn_implementation="sdpa")
    prompt=model.create_voice_clone_prompt(ref_audio=ref,ref_text=transcript or None,
                                           x_vector_only_mode=not bool(transcript))
    with tempfile.TemporaryDirectory() as work:
        render_line(model,prompt,sentences,Path(out),Path(work),.92)
if __name__=="__main__":main()

