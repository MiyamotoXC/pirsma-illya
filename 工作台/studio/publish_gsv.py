"""Render selected GPT-SoVITS takes and publish only reviewed synthetic lines."""
import hashlib, sys
from pathlib import Path
from html import escape
from library import BASE,ROOT,VOICE,PACKS,read,write,draft_file,publish
from refresh_voices import duration
from generate_dialogue import export_dialogue,standalone_audio
from emotion import plan

V=ROOT/"日语原声"
ROLE="illya"
OUT=BASE/"试听记录/GPT-SoVITS-伊莉雅"
TARGET=V/"GPT-SoVITS/illya-04-clean-v1"
PROFILE=read(OUT/"评分.json")
assert PROFILE["preferred"]=="04" and BASE.name=="魔伊"

def synth_lines(data,teams):
    for x in data["lines"]+[x for group in teams.values() for s in group for x in s if x["role"]==ROLE]:
        if not x.get("nativeSource") and x.get("origin","").startswith("AI合成"):
            yield x

def spoken(line):
    return (line["japanese"].replace("美遊、窓","みゆ！窓").replace("美遊、","ミユ。")
            .replace("クロ、プリン半分こ","クロ、プリン、半分こ")
            .replace("筆箱","ふでばこ").replace("三人","さんにん").replace("見てたよ","みてたよ"))

def target(line):
    if line["id"]=="team-illya+kuro-0-0" and line["japanese"]=="クロ、プリン半分こしない？" and (TARGET/"布丁04.wav").exists():
        return TARGET/"布丁04.wav"
    return TARGET/(line["id"].replace("+","_")+"-"+hashlib.sha256(spoken(line).encode()).hexdigest()[:10]+".wav")

def main():
    paths=[draft_file(ROLE),V/"team.json",VOICE,PACKS/"active.json",V/"试听.html",BASE/"语音台词.txt"]
    data,teams,catalog=map(read,paths[:3])
    lines=list(synth_lines(data,teams))
    if not lines:raise ValueError("未找到合成语音")
    TARGET.mkdir(parents=True,exist_ok=True)
    if sys.argv[1]=="render":
        import gsv_illya as g
        for i,line in enumerate(lines,1):
            if sys.argv[2:] and str(i) not in sys.argv[2:]:continue
            if target(line).name=="布丁04.wav":continue
            parts=plan(spoken(line),next(iter(line.get("events",[])),""),line["text"])
            print(i,line["id"],parts,flush=True)
            import tempfile,wave
            phrases=[spoken(line)]
            if "両目" in spoken(line):
                phrases=["みてたよ。私もできる！","あれ、両目閉じちゃった。"]
            elif len(parts)>1 and len(spoken(line))>=20:
                phrases=[part for part,_ in parts]
            with tempfile.TemporaryDirectory() as td:
                clips=[]
                for j,phrase in enumerate(phrases):
                    part=Path(td)/f"{j}.wav"
                    for seed in (PROFILE["seed"],705,619):
                        try:
                            g.audition([PROFILE["reference"]],seed,phrase,part,PROFILE)
                            break
                        except ValueError:
                            if seed==619:raise
                    with wave.open(str(part)) as f:
                        clips.append(f.readframes(f.getnframes()))
                with wave.open(str(target(line)),"wb") as f:
                    f.setparams((1,2,44100,0,"NONE","not compressed"))
                    f.writeframes(bytes(13230).join(clips))
        return
    if sys.argv[1]!="publish":raise ValueError("render or publish")
    old={p:p.read_bytes() for p in paths}
    backup=OUT/"04发布前.json"
    if not backup.exists():write(backup,dict(draft=data,team=teams,active=read(paths[3])))
    html=['<meta charset="utf-8"><title>伊莉雅 · 04 合成台词</title><style>body{font:16px/1.65 system-ui;margin:32px auto;padding:0 14px;max-width:700px;background:#fff7fb;color:#502638}audio{width:100%}section{background:white;border-radius:14px;padding:15px;margin:14px 0}</style><h1>伊莉雅 · GPT-SoVITS 04</h1>']
    for i,line in enumerate(lines,1):
        p=target(line)
        sec=duration(p)
        if not .6<sec<9:raise ValueError(p)
        line.update(audio=p.relative_to(ROOT).as_posix(),seconds=sec,gsvProfile="illya-v2/04",
                    origin="AI合成 · GPT-SoVITS v2 · 04",reference="日语原声/伊莉雅原声库/286-0_H110.mp3")
        html.append(f'<section>{i:02}　{escape(line["text"])}<br>{escape(line["japanese"])}<audio controls src="{p.name}"></audio></section>')
    html.append('<script>document.addEventListener("play",e=>document.querySelectorAll("audio").forEach(a=>{if(e.target!==a)a.pause()}),true)</script>')
    (TARGET/"试听.html").write_text(standalone_audio("".join(html),TARGET),"utf8")
    if any(p.read_bytes()!=old[p] for p in paths):raise RuntimeError("数据发生变化")
    try:
        write(paths[0],data)
        write(paths[1],teams)
        export_dialogue(catalog,teams)
        print(publish(ROLE))
    except Exception:
        for p,payload in old.items():p.write_bytes(payload)
        raise

if __name__=="__main__":
    main()
