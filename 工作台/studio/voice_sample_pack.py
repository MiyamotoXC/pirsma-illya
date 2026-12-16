"""Compare five original voice references per character on the same Japanese line."""
from pathlib import Path
import subprocess
import tempfile
import zipfile

from library import BASE, ROOT

TEXT = "おはよう！　今日も一緒にがんばろうね！"
OUTPUT = BASE / "同句声线试听"
REFERENCES={
 "illya":("伊莉雅",("H183","嬉しいなあ！素敵だなあ！"),("H032","頑張って！私も応援するから！")),
 "kuro":("小黑",("M020","わわ、すっごーい！"),("N013","よろしくね！")),
 "miyu":("美游",("I022","うん、なんだかちょっと楽しいみたい。"),("G052","私の夜空にまた一つ大切な星が生まれました。")),
}

EXTRA = {
    "illya": [("H061", "おっきな入道雲を見てると、走り出したくなっちゃうよね。"),
              ("H030", "お疲れ様です。"), ("S013", "でも、精一杯頑張ります！")],
    "kuro": [("M021", "頑張ったのね！やろう！"),
             ("H030", "お仕事行かなくていいの？それとも二人でゴロゴロする？"),
             ("S013", "だって、姉の方が優秀に決まってるでしょ？")],
    "miyu": [("H170", "よかった、ここにはイリヤもいるんですね。"),
             ("H020", "顔に疲れが見えます。"),
             ("H120", "世界にはこんなに多様な人たちが溢れていたんですね。")],
}


def render():
    from qwen_voice import Qwen3TTSModel, torch
    from emotion import plan, render_line
    sentences = plan(TEXT)

    torch.set_num_threads(8)
    gpu = torch.cuda.is_available()
    engine = Qwen3TTSModel.from_pretrained(str(Path(__file__).resolve().parents[1] / "模型/qwen-tts"),
        device_map="cuda:0" if gpu else "cpu",
        dtype=torch.bfloat16 if gpu and torch.cuda.is_bf16_supported() else torch.float32,
        attn_implementation="sdpa")
    OUTPUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT) as work:
        for role, (name, *refs) in REFERENCES.items():
            refs.extend(EXTRA[role])
            pending = [(OUTPUT / f"{role}-{i:02}.wav", ROOT / "日语原声" / name / (key+".wav"), text)
                       for i, (key, text) in enumerate(refs, 1)
                       if not (OUTPUT / f"{role}-{i:02}.wav").exists()]
            for start in range(0, len(pending), 3):
                batch = pending[start:start+3]
                prompts = engine.create_voice_clone_prompt(ref_audio=[str(p) for _,p,_ in batch],
                    ref_text=[text for _,_,text in batch], x_vector_only_mode=False)
                for (target, ref, _), prompt in zip(batch, prompts):
                    result = Path(work) / target.name
                    render_line(engine, [prompt], sentences, result, Path(work), .92)
                    result.replace(target)
                    print(target.name, ref.name, flush=True)


def package():
    files = []
    groups = []
    for role, (name, *refs) in REFERENCES.items():
        rows = []
        for number, (key, _) in enumerate(refs + EXTRA[role], 1):
            clip = OUTPUT / f"{role}-{number:02}.wav"
            if not clip.is_file():
                raise FileNotFoundError(clip)
            files.append(clip)
            rows.append(f'<li><b>{number:02}</b><audio aria-label="{name} {number}" controls '
                        f'preload="metadata" src="{clip.name}"></audio></li>')
        groups.append(f'<section><h2>{name}</h2><ol>{"".join(rows)}</ol>'
                      f'<button type="button">连续试听{name}的五条</button></section>')
    page = OUTPUT / "试听.html"
    template = Path(__file__).with_name("voice_comparison.html").read_text("utf8")
    page.write_text(template.replace("{{line}}", TEXT).replace("{{groups}}", "".join(groups)), "utf8")
    with zipfile.ZipFile(OUTPUT.with_suffix(".zip"), "w", zipfile.ZIP_DEFLATED) as archive:
        for file in [page, *files]:
            archive.write(file, file.name)


if __name__ == "__main__":
    render()
    package()
