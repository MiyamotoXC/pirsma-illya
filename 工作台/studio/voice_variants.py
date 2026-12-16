"""Make controlled timbre comparisons from the selected rendered takes."""
from pathlib import Path
import shutil
import subprocess
import wave
import zipfile

from voice_sample_pack import BASE, OUTPUT, TEXT

DEST = BASE / "声线微调试听"
SELECTION = {"illya": ("伊莉雅", 1), "kuro": ("小黑", 5), "miyu": ("美游", 2)}
# Semitone shift, vowel resonance, and two broad EQ bands (Hz, dB).
VARIANTS = [
    ("明亮", 0, "preserved", (480, -2), (3600, 3.5)),
    ("温柔", 0, "preserved", (650, 2.5), (3800, -3.5)),
    ("轻快", .85, "preserved", (550, -1), (2800, 1.8)),
    ("沉稳", -.85, "preserved", (480, 2), (3200, -1)),
    ("清甜", .55, "shifted", (1050, 2.5), (5100, 1.5)),
]


def modify(source, target, semitones, formant, *bands):
    with wave.open(str(source)) as wav:
        frames = wav.getnframes()
        assert wav.getframerate() == 44100
    filters = []
    if semitones:
        pitch = 2 ** (semitones / 12)
        filters.append(f"rubberband=pitch={pitch}:pitchq=quality:formant={formant}")
    for frequency, gain in bands:
        filters.append(f"equalizer=f={frequency}:t=q:w=0.85:g={gain}")
    from voice_quality import FILTER, inspect
    filters.extend([FILTER, "apad", f"atrim=end_sample={frames}"])
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source),
                    "-af", ",".join(filters), "-c:a", "pcm_s16le", str(target)], check=True)
    inspect(target)


def main():
    DEST.mkdir(exist_ok=True)
    groups = []
    files = []
    for role, (name, number) in SELECTION.items():
        original = DEST / f"{role}-base.wav"
        shutil.copyfile(OUTPUT / f"{role}-{number:02}.wav", original)
        clips = [(f"原版 {number:02}", original)]
        if role != "miyu":
            for index, (label, *settings) in enumerate(VARIANTS, 1):
                target = DEST / f"{role}-{index:02}.wav"
                modify(original, target, *settings)
                clips.append((f"{index:02} {label}", target))
        rows = []
        for label, clip in clips:
            files.append(clip)
            rows.append(f'<li><b style="white-space:nowrap">{label}</b><audio controls preload="metadata" '
                        f'aria-label="{name} {label}" src="{clip.name}"></audio></li>')
        control = '<p>已选定</p>' if role == "miyu" else '<button type="button">连播原版和五个微调版</button>'
        groups.append(f'<section><h2>{name}</h2><ol>{"".join(rows)}</ol>{control}</section>')
    template = Path(__file__).with_name("voice_comparison.html").read_text("utf8")
    page = DEST / "试听.html"
    page.write_text(template.replace("同句声线试听", "声线微调试听")
                    .replace("{{line}}", TEXT).replace("{{groups}}", "".join(groups))
                    .replace("每人五段不同的原声参考，统一按 92% 语速合成。可按角色和编号反馈。",
                             "伊莉雅和小黑各有五个微调版。每组首条是上轮原版，语速均为 92%。")
                    .replace("320px", "355px"), "utf8")
    with zipfile.ZipFile(DEST.with_suffix(".zip"), "w", zipfile.ZIP_DEFLATED) as archive:
        for file in [page, *files]:
            archive.write(file, file.name)


if __name__ == "__main__":
    main()
