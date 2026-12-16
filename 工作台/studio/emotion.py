"""Local Japanese sentence planning shared by the studio and offline renders."""
import re
import subprocess


# Sampling temperature, pitch in semitones, relative speed, presence gain in dB.
PROFILES = {
    "日常": (.72, 0, 1, 0),
    "开心": (.81, .45, 1.025, 1.4),
    "鼓励": (.78, .25, 1.015, 1),
    "惊讶": (.84, .8, 1.045, 1.6),
    "害羞": (.69, .2, .965, -1),
    "温柔": (.65, -.2, .965, -1.4),
    "困倦": (.60, -.55, .92, -2),
    "好奇": (.76, .3, 1, .7),
    "轻快日常": (.77, .32, 1.018, .85),
    "元气开心": (.84, .78, 1.045, 1.95),
    "元气鼓励": (.82, .62, 1.035, 1.7),
    "灵动好奇": (.79, .55, 1.018, 1.25),
    "活泼惊讶": (.84, .9, 1.05, 1.85),
    "含笑温柔": (.69, .02, .98, -.7),
    "含笑害羞": (.71, .33, .98, -.5),
}
UPBEAT = dict(zip(("日常","开心","鼓励","好奇","惊讶","温柔","害羞"),
                  ("轻快日常","元气开心","元气鼓励","灵动好奇","活泼惊讶","含笑温柔","含笑害羞")))
RULES = [
    ("困倦", r"眠[いそく]|おやすみ|ふわぁ|寝よう|寝るね|晚安|好困"),
    ("惊讶", r"びっくり|驚い|まさか|うそ[！？]|ええっ|わっ|きゃっ|吓|居然"),
    ("害羞", r"恥ずかし|照れ|えへへ|もじもじ|見ないで|害羞|不好意思"),
    ("鼓励", r"がんば|頑張|応援|きっとでき|ファイト|加油"),
    ("开心", r"うれし|嬉し|やった|楽しい|おめでとう|おはよう|わあ|大好き|太好了|早上好"),
    ("温柔", r"お疲れ|大丈夫|おかえり|休も|休んで|ありがとう|安心|無理し|辛苦|谢谢|欢迎回来"),
    ("好奇", r"[?？]|かな[。…]?$|どうして"),
    ("开心", r"[!！]"),
]


def plan(text, scene="", subtitle="", style=""):
    parts = [s.strip() for s in re.findall(r"[^。！？!?]+[。！？!?]*", text) if s.strip()]
    if not parts:
        raise ValueError("请填写有效的台词")
    fallback = {"goodnight":"困倦", "morning":"开心", "birthday":"开心",
                "break":"温柔", "focus_start":"鼓励"}.get(scene, "日常")
    result = []
    for part in parts:
        label = next((name for name, pattern in RULES if re.search(pattern, part)), None)
        if label is None and len(parts) == 1:
            label = next((name for name, pattern in RULES if re.search(pattern, subtitle)), None)
        label = label or fallback
        if style == "upbeat" and scene != "goodnight":
            # Only change the spoken prompt. Preserve subtitles and questions.
            if label in ("开心", "鼓励") or (label == "日常" and re.search(r"(よ|ね|んだ|しよう|できる)。$", part)):
                part = re.sub(r"。$", "！", part)
            label = UPBEAT.get(label, label)
        result.append((part, label))
    return result


def finish(segments, target, tempo=1):
    command = ["ffmpeg", "-nostdin", "-y", "-v", "error"]
    chains = []
    for i, (path, label) in enumerate(segments):
        command.extend(["-i", str(path)])
        _, pitch, speed, gain = PROFILES[label]
        effects = ["aresample=44100", "aformat=channel_layouts=mono"]
        if pitch:
            effects.append(f"rubberband=pitch={2**(pitch/12)}:formant=preserved:pitchq=quality")
        effects.extend([f"atempo={speed*tempo}", f"equalizer=f=3000:t=q:w=1:g={gain}"])
        chains.append(f"[{i}:a]" + ",".join(effects) + f"[voice{i}]")
    inputs = "".join(f"[voice{i}]" for i in range(len(segments)))
    from voice_quality import FILTER, trim_pauses
    chains.append(f"{inputs}concat=n={len(segments)}:v=0:a=1,{FILTER}[out]")
    subprocess.run(command + ["-filter_complex", ";".join(chains), "-map", "[out]",
                              "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(target)], check=True)
    trim_pauses(target)


def render_line(model, prompt, sentences, target, work, tempo=1):
    import soundfile as sf
    segments = []
    for i, (text, label) in enumerate(sentences):
        samples, rate = model.generate_voice_clone(
            text=text, language="Japanese", voice_clone_prompt=prompt,
            temperature=PROFILES[label][0], top_k=32, top_p=.9, do_sample=True,
            subtalker_dosample=True, max_new_tokens=180)
        path = work / f"sentence-{i}.wav"
        sf.write(path, samples[0], rate)
        segments.append((path, label))
    finish(segments, target, tempo)
