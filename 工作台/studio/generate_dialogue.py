"""Generate checked-in dialogue clips from per-character local references."""
from html import escape
from pathlib import Path
import subprocess
import tempfile
import wave

from library import ROOT, BASE, VOICE, draft_file, read, write


def main():
    from qwen_voice import torch, Qwen3TTSModel
    from emotion import plan, render_line

    spec=read(BASE/"制作草稿/dialogue_source.json")
    voices=read(VOICE)
    refs={}
    names={}
    for actor in voices["characters"]:
        role=actor["id"]
        names[role]=actor["name"]
        clip={"illya":"H030","kuro":"M021","miyu":"H020"}[role]
        refs[role]=next(p for p in (ROOT/"日语原声").glob(f"{actor['name']}/{clip}.wav"))
    torch.set_num_threads(8)
    cuda=torch.cuda.is_available()
    engine=None
    prompts={}
    with tempfile.TemporaryDirectory() as td:
        emotions={}

        def target(role,key):
            return ROOT/f"日语原声/桌宠台词/{role}-{key}.wav"

        def duration(path):
            if not path.exists():return 0
            with wave.open(str(path),"rb") as wav:return wav.getnframes()/wav.getframerate()

        def render_batch(role,items):
            nonlocal engine
            if engine is None:
                engine=Qwen3TTSModel.from_pretrained(str(Path(__file__).resolve().parents[1]/"模型/qwen-tts"),
                    device_map="cuda:0" if cuda else "cpu",
                    dtype=torch.bfloat16 if cuda and torch.cuda.is_bf16_supported() else torch.float32,
                    attn_implementation="sdpa")
            if role not in prompts:
                prompts[role]=engine.create_voice_clone_prompt(ref_audio=str(refs[role]),x_vector_only_mode=True)
            for key,jp in items:
                sentences=plan(jp)
                emotions[role,key]=[label for _,label in sentences]
                output=target(role,key)
                output.parent.mkdir(exist_ok=True)
                temp_file=output.with_suffix(".tmp.wav")
                render_line(engine,prompts[role],sentences,temp_file,Path(td),.92)
                temp_file.replace(output)
                print(f"{role}/{key} {duration(output):.1f}s",flush=True)

        tasks={role:[] for role in refs}
        for line_id,(jp,_) in spec["replace"].items():
            role,key=line_id.split(".")
            tasks[role].append((key,jp))
        for party,scenes in spec["teams"].items():
            for i,scene in enumerate(scenes):
                for j,(role,jp,_) in enumerate(scene):
                    tasks[role].append((f"team-{party}-{i}-{j}",jp))
        for role,items in tasks.items():
            for attempt in range(3):
                pending=[(k,jp) for k,jp in items if not 0.8<=duration(target(role,k))<12.8]
                if not pending:break
                step=4 if cuda and attempt==0 else 2
                for start in range(0,len(pending),step):
                    render_batch(role,pending[start:start+step])
            if any(not 0.8<=duration(target(role,k))<12.8 for k,_ in items):
                raise RuntimeError("语音过短或重复过长，继续运行以重试 "+role)

        def make(role,key,japanese,subtitle):
            output=target(role,key)
            seconds=duration(output)
            path=output.relative_to(ROOT).as_posix()
            return dict(japanese=japanese,text=subtitle,audio=path,seconds=seconds,origin="AI合成 · Qwen3-TTS",
                        emotions=emotions.get((role,key),[label for _,label in plan(japanese)]))

        for actor in voices["characters"]:
            role=actor["id"]
            for i,line in enumerate(actor["lines"]):
                if line.get("nativeSource") or line.get("gsvProfile") or line["id"] not in spec["replace"]:continue
                jp,zh=spec["replace"][line["id"]]
                upgraded=dict(line,**make(role,line["id"].split(".")[1],jp,zh))
                upgraded.pop("sourceAudio",None)
                actor["lines"][i]=upgraded
        existing=ROOT/"日语原声/team.json"
        native={x["id"]:x for scenes in (read(existing) if existing.exists() else {}).values()
                for scene in scenes for x in scene if x.get("nativeSource") or x.get("gsvProfile")}
        teams={}
        for party,scenes in spec["teams"].items():
            teams[party]=[]
            for i,scene in enumerate(scenes):
                exchange=[]
                for j,(role,jp,zh) in enumerate(scene):
                    key=f"team-{party}-{i}-{j}"
                    if key in native and native[key]["role"]==role:
                        exchange.append(native[key])
                        continue
                    exchange.append(dict(make(role,key,jp,zh),id=key,role=role))
                teams[party].append(exchange)
    if all("sourceAudio" not in l for a in voices["characters"] for l in a["lines"]):
        voices["source"]="日服原声剪辑与本地合成台词，详见各条 origin"
    write(VOICE,voices)
    write(ROOT/"日语原声/team.json",teams)
    for actor in voices["characters"]:
        file=draft_file(actor["id"])
        if not file.exists():continue
        data=read(file)
        by_id={line["id"]:line for line in actor["lines"]}
        data["lines"]=[by_id.get(line["id"],line) for line in data["lines"]]
        write(file,data)
    export_dialogue(voices,teams)


def standalone_audio(html, folder):
    """Keep local previews playable without access to neighbouring files."""
    import base64, re, wave
    from html import unescape
    def embed(match):
        path=(folder/unescape(match[1])).resolve()
        if folder.resolve() not in path.parents or path.suffix.lower() != ".wav":
            raise ValueError("试听音频路径无效 " + str(path))
        with wave.open(str(path)) as f:
            duration=f.getnframes()/f.getframerate()
        data=base64.b64encode(path.read_bytes()).decode("ascii")
        return (f'<div style="font-size:14px;color:#83405d">{duration:.2f} 秒</div>'
                f'<audio controls preload="metadata" src="data:audio/wav;base64,{data}"></audio>')
    return re.sub(r'<audio controls(?: preload="none")? src="(?!data:)([^"]+)"></audio>',embed,html)


def export_dialogue(voices,teams):
    names={actor["id"]:actor["name"] for actor in voices["characters"]}
    cards=[]
    def card(name,line):
        src=escape(line["audio"].split("/",1)[1],quote=True)
        kind="原声" if line.get("nativeSource") else "合成" if "AI合成" in line.get("origin","") else "录音"
        cards.append(f'<p><strong>{escape(name)} · {kind}</strong>　{escape(line["text"])}<br>'
                     f'{escape(line.get("japanese",""))}<br><audio controls preload="none" src="{src}"></audio></p>')
    for actor in voices["characters"]:
        cards.append(f'<h2>{escape(actor["name"])} · 单人</h2>')
        file=draft_file(actor["id"])
        lines=read(file)["lines"] if file.exists() else actor["lines"]
        for line in lines:card(actor["name"],line)
    for party,scenes in teams.items():
        cards.append("<h2>"+escape("＋".join(names[r] for r in party.split("+")))+" · 组队</h2>")
        for i,lines in enumerate(scenes,1):
            cards.append(f"<h3>对话 {i}</h3>")
            for line in lines:card(names[line["role"]],line)
    heads='<!doctype html><meta charset="utf-8"><title>魔伊语音试听</title><style>body{max-width:760px;margin:36px auto;padding:0 14px;background:#fff8fc;color:#453144;font:16px/1.65 system-ui}h2{border-bottom:1px solid #efc8dc}audio{width:100%}</style><h1>魔伊日语台词</h1>'
    folder=ROOT/"日语原声"
    (folder/"试听.html").write_text(standalone_audio(heads+"".join(cards),folder),"utf8")
    export_text(voices,teams,names)


def export_text(voices,teams,names):
    output=["《魔法少女伊莉雅》桌宠语音台词","「原声优先」为日服录音剪辑，「GPT-SoVITS」与「新版声线」为本地合成。",""]
    labels={"morning":"早上","noon":"午间","evening":"傍晚","goodnight":"晚安",
            "startup":"见面","tap":"点击","focus_start":"开始专注","focus_end":"专注结束",
            "break":"休息","birthday":"生日","custom":"自定义"}
    for actor in voices["characters"]:
        file=draft_file(actor["id"])
        lines=read(file)["lines"] if file.exists() else actor["lines"]
        output.extend([f"【{actor['name']} · 单人 · {len(lines)} 条】",""])
        for line in lines:
            events="、".join(labels.get(e,e) for e in line["events"])
            output.extend([f"{line['id']} ｜ {events}",f"  日文 {line.get('japanese','')}",f"  中文 {line['text']}",
                           f"  音频 {line['audio']}",""])
    for party,scenes in teams.items():
        output.extend(["【"+" ＋ ".join(names[r] for r in party.split("+"))+" · 组队】",""])
        for i,scene in enumerate(scenes,1):
            output.append(f"对话 {i} ｜ {names[scene[0]['role']]}先开口")
            for line in scene:
                output.extend([f"  {names[line['role']]} · 日文 {line['japanese']}",f"  中文 {line['text']}",
                               f"  音频 {line['audio']}"])
            output.append("")
    (BASE/"语音台词.txt").write_text("\n".join(output),"utf-8-sig")


if __name__=="__main__":
    main()
