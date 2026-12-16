"""Render the existing dialogue using the references selected in the voice audition."""
import hashlib
import json
import re
from pathlib import Path
import subprocess
import tempfile
import wave

from generate_dialogue import export_dialogue
from emotion import PROFILES, plan, finish
from library import BASE, PACKS, ROOT, VOICE, draft, draft_file, publish, read, write
from voice_sample_pack import REFERENCES, TEXT

VOICE_TEMPO = .92


def duration(path):
    if not path.exists():
        return 0
    with wave.open(str(path)) as audio:
        if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (44100, 1, 2):
            return 0
        return audio.getnframes() / audio.getframerate()


def playback_clip(source):
    # Always stretch the original recording so repeated releases keep the same tempo.
    target = source.with_name(f"{source.stem}-tempo{VOICE_TEMPO:g}.wav")
    expected = duration(source) / VOICE_TEMPO
    if not target.exists() or target.stat().st_mtime_ns < source.stat().st_mtime_ns or abs(duration(target) - expected) > .06:
        with tempfile.TemporaryDirectory(dir=target.parent) as work:
            output = Path(work) / "playback.wav"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(source),
                            "-af", f"atempo={VOICE_TEMPO}", "-c:a", "pcm_s16le", str(output)], check=True)
            if abs(duration(output) - expected) > .06:
                raise ValueError(f"语速调整后时长异常 {source.name}")
            output.replace(target)
    return target


def refresh(only=None):
    catalogue = read(VOICE)
    team_file = ROOT / "日语原声/team.json"
    teams = read(team_file)
    actors = [a for a in catalogue["characters"] if only is None or a["id"] == only]
    roles = [actor["id"] for actor in actors]
    if not roles:
        raise ValueError("未找到指定角色")
    active_file = PACKS / "active.json"
    manifest_files = [VOICE, team_file, active_file, *(draft_file(role) for role in roles)]
    previous = {path: path.read_bytes() for path in manifest_files}
    drafts = {role: draft(role) for role in roles}
    selected = read(ROOT / "日语原声/已选声线/声线.json")
    jobs = {}

    def stage(role, line):
        if line.get("nativeSource") or line.get("gsvProfile"):
            if not duration(ROOT / line["audio"]):
                raise ValueError("缺少已固定的录音 " + line["id"])
            return True
        # The audition clips were briefly imported as standalone dialogue.
        if line.get("origin", "").endswith("试听确认"):
            return False
        japanese = line.get("japanese", "").strip()
        if not japanese:
            raise ValueError("缺少日语台词 " + line["id"])
        events = line.get("events", [])
        spoken = japanese.replace("美遊", "みゆ").replace("曲がってない", "まがってない")
        for word, reading in (("後ろを見てる","うしろを見てる"), ("輪投げ","わなげ"),
                              ("指相撲","ゆびずもう"), ("顔洗って","顔をあらって"),
                              ("窓の外を","まどのそとを"), ("綿あめの屋台","わたあめのやたい")):
            spoken = spoken.replace(word, reading)
        if selected.get(role, {}).get("style") == "upbeat":
            for word, reading in (("みゆとお弁当", "ミユと、お弁当"), ("みゆとたくさん", "ミユと、たくさん"),
                                  ("今夜は空が", "今夜は、そらが"), ("遊園地に", "ゆうえんちに"),
                                  ("筆箱に", "ふでばこに")):
                spoken = spoken.replace(word, reading)
        sentences = plan(spoken, next(iter(events), ""), line.get("text", ""),
                         selected.get(role, {}).get("style", ""))
        line["emotions"] = [label for _, label in sentences]
        if role in selected:
            entry = selected[role]
            source = ROOT / "日语原声/已选声线" / entry["sample"]
            transcript = entry.get("sample_text", TEXT)
        else:
            name, bright, calm = REFERENCES[role]
            key, transcript = calm if sentences[0][1] in ("困倦", "温柔", "害羞") else bright
            source = ROOT / "日语原声" / name / (key + ".wav")
        settings = [sentences, [PROFILES[label] for _, label in sentences], transcript, hashlib.sha256(source.read_bytes()).hexdigest()]
        signature = hashlib.sha256(json.dumps(settings, ensure_ascii=False).encode()).hexdigest()[:12]
        filename = re.sub(r"[^\w.-]", "_", line["id"]) + "-" + signature + ".wav"
        output = ROOT / "日语原声/新版声线" / role / filename
        jobs.setdefault((role, transcript, source), {})[output] = sentences
        line.update(audio=output.relative_to(ROOT).as_posix(),
                    origin="AI合成 · Qwen3-TTS · 已选声线",
                    reference=source.relative_to(ROOT).as_posix())
        return True

    for actor in actors:
        role = actor["id"]
        actor["lines"] = [line for line in actor["lines"] if stage(role, line)]
        actor_draft = drafts[role]
        actor_draft["lines"] = [line for line in actor_draft["lines"] if stage(role, line)]
    for scenes in teams.values():
        for scene in scenes:
            for line in scene:
                if line["role"] in roles:
                    stage(line["role"], line)

    model = None
    total = sum(len(entries) for entries in jobs.values())
    done = 0
    with tempfile.TemporaryDirectory(dir=BASE / "制作草稿") as work:
        for (role, transcript, source), entries in jobs.items():
            pending = [(path, japanese) for path, japanese in entries.items() if not .8 < duration(path) < 12.4]
            if pending and model is None:
                from qwen_voice import Qwen3TTSModel, torch
                torch.set_num_threads(8)
                cuda = torch.cuda.is_available()
                model = Qwen3TTSModel.from_pretrained(str(Path(__file__).resolve().parents[1] / "模型/qwen-tts"),
                        device_map="cuda:0" if cuda else "cpu",
                        dtype=torch.bfloat16 if cuda and torch.cuda.is_bf16_supported() else torch.float32,
                        attn_implementation="sdpa")
            if pending:
                prompt = model.create_voice_clone_prompt(ref_audio=str(source), ref_text=transcript,
                                                        x_vector_only_mode=False)
                for attempt in range(3):
                    from collections import defaultdict
                    import soundfile as sf
                    groups = defaultdict(list)
                    pieces = {}
                    for path, sentences in pending:
                        pieces[path] = []
                        for index, (text, label) in enumerate(sentences):
                            clip = Path(work) / f"{path.stem}-{index}.wav"
                            groups[label].append((clip, text))
                            pieces[path].append((clip, label))
                    step = 5 if cuda and not attempt else 1
                    for label, parts in groups.items():
                        for start in range(0, len(parts), step):
                            batch = parts[start:start+step]
                            sounds, rate = model.generate_voice_clone(
                                text=[text for _, text in batch], language="Japanese",
                                voice_clone_prompt=prompt*len(batch), max_new_tokens=140,
                                do_sample=True, temperature=PROFILES[label][0],
                                top_k=32, top_p=.9, subtalker_dosample=True)
                            for (clip, _), samples in zip(batch, sounds):
                                sf.write(clip, samples, rate)
                            print(role, label, start+len(batch), "/", len(parts), flush=True)
                    for path, segments in pieces.items():
                        path.parent.mkdir(parents=True, exist_ok=True)
                        target = Path(work) / "line.wav"
                        finish(segments, target)
                        target.replace(path)
                    pending = [(path, jp) for path, jp in pending if not .8 < duration(path) < 12.4]
                    if not pending:
                        break
                if pending:
                    raise RuntimeError("语音时长异常 " + ", ".join(path.name for path, _ in pending))
            done += len(entries)
            print(f"{done}/{total}", flush=True)

    def set_playback(line):
        if line.get("nativeSource") or line.get("gsvProfile"):
            return
        clip = playback_clip(ROOT / line["audio"])
        line["audio"] = clip.relative_to(ROOT).as_posix()
        line["seconds"] = duration(clip)

    for actor in actors:
        for line in (*actor["lines"], *drafts[actor["id"]]["lines"]):
            set_playback(line)
    for scenes in teams.values():
        for scene in scenes:
            for line in scene:
                if line["role"] in roles:
                    set_playback(line)
    if any(path.read_bytes() != previous[path] for path in manifest_files):
        raise RuntimeError("制作草稿或正式版在合成期间发生变化，请重新运行")
    try:
        for role, data in drafts.items():
            write(draft_file(role), data)
            print(role, publish(role), flush=True)
        write(VOICE, catalogue)
        write(team_file, teams)
        export_dialogue(catalogue, teams)
    except Exception:
        for path, content in previous.items():
            path.write_bytes(content)
        raise


if __name__ == "__main__":
    import argparse
    import os
    parser = argparse.ArgumentParser(description="旧版 Qwen TTS 批量补生成脚本（魔伊正式版已改用 GPT-SoVITS v2）")
    parser.add_argument("--role")
    parser.add_argument("--force", action="store_true", help="明确确认覆盖当前产品语音（魔伊正式版请勿随意使用）")
    args = parser.parse_args()
    product = os.environ.get("PET_PRODUCT", "魔伊")
    if product == "魔伊" and not args.force:
        raise SystemExit(
            "已拦截：魔伊正式版语音已定稿并改用本地 GPT-SoVITS v2，请勿直接用旧 Qwen TTS 覆盖。\n"
            "如需调整魔伊语音，请参阅 工作台/GPT-SoVITS-日语训练.md 并使用 gsv_illya.py / publish_gsv.py。\n"
            "若确实需要强制执行旧脚本，请显式追加 --force 参数。"
        )
    refresh(args.role)
