"""Build a blind comparison from original recordings without publishing any takes."""
from library import BASE, ROOT, MODELS, read, write
from pathlib import Path
import tempfile

BANK = ROOT / "日语原声/伊莉雅原声库"
OUT = BASE / "试听记录/伊莉雅多原声"
TEXT = "おはよう！　今日も一緒にがんばろうね！"
SETS = [
    ("清亮鼓励",136,[("H032","頑張って！私も応援するから！"),("G043","これからももっともっと頑張るからね！")]),
    ("夏日闲聊",136,[("H060","私は夏が好き！夏生まれだからかなぁ。"),("H061","おっきな入道雲を見てると、走り出したくなっちゃうよね。")]),
    ("轻快日常",286,[("H110","いっぱい遊ぶためには、何より健康大事！"),("H111","ちゃんと毎朝ラジオ体操しなきゃね！")]),
    ("兴奋期待",286,[("H083","この夏の間に、みんなとたっくさん思い出を作りたい！"),("H084","どれかひとつなんて決められないよ！")]),
    ("开心分享",136,[("H011","ルビーと一緒にバースデーケーキ作ったよ！食べて食べて！"),("H183","嬉しいなぁ、素敵だなぁ！")]),
]
POOL = {136:"H011 H020 H031 H032 H060 H061 H160 H180 H181 H183 G020 G021 G030 G043 S011 S013",
        286:"H101 H110 H111 H112 H132 H134 H061 H083 H084 H180 H181 H182 H183 H190"}


def trim(path):
    import soundfile as sf
    import numpy as np
    x, rate=sf.read(path)
    hop=rate//100
    voiced=np.flatnonzero(np.max(np.abs(x[:len(x)//hop*hop].reshape(-1,hop)),axis=1)>.012)
    if not len(voiced):
        raise ValueError("无有效声音")
    start=max(0,voiced[0]-12)
    pieces=[]
    for j in np.flatnonzero(np.diff(voiced)>75):
        pieces.append(x[start*hop:(voiced[j]+26)*hop])
        start=voiced[j+1]-25
    pieces.append(x[start*hop:(voiced[-1]+18)*hop])
    sf.write(path,np.concatenate(pieces),rate)


def render():
    from qwen_voice import Qwen3TTSModel, torch
    import numpy as np
    import soundfile as sf
    from faster_whisper.audio import decode_audio
    from emotion import finish
    OUT.mkdir(parents=True,exist_ok=True)
    torch.manual_seed(2026)
    torch.set_num_threads(6)
    gpu=torch.cuda.is_available()
    engine=Qwen3TTSModel.from_pretrained(str(MODELS/"qwen-tts"),device_map="cuda:0" if gpu else "cpu",
          dtype=torch.bfloat16 if gpu and torch.cuda.is_bf16_supported() else torch.float32,attn_implementation="sdpa")
    rows=read(BANK/"转写.json")
    samples={}
    vectors={}
    for actor, keys in POOL.items():
        for key in keys.split():
            name=f"{actor}-0_{key}.mp3"
            if "マスター" in rows[name]["text"]:raise ValueError(name)
            x=decode_audio(str(BANK/name),sampling_rate=24000)
            x=x/max(.01,np.max(np.abs(x)))*.85
            samples[name]=x
            vectors[name]=engine.model.extract_speaker_embedding(x,24000).float()
    unit=lambda v:torch.nn.functional.normalize(v,dim=-1)
    anchor=unit(torch.stack([unit(vectors[f"136-0_{k}.mp3"]) for k in ("H060","H061","H032","G043")]).mean(0))
    ranked=sorted(vectors,key=lambda k:float(unit(vectors[k])@anchor),reverse=True)
    keep=ranked[:20]
    center=unit(torch.stack([unit(vectors[k]) for k in keep]).mean(0))
    write(OUT/"参考集.json",dict(pool=keep,comparison=SETS,text=TEXT))
    prompts=[]
    for i,(title,actor,parts) in enumerate(SETS,1):
        keys=[f"{actor}-0_{k}.mp3" for k,_ in parts]
        print(i,title,[(k,round(float(unit(vectors[k])@anchor),3)) for k in keys],flush=True)
        x=np.concatenate([samples[keys[0]],np.zeros(3600,dtype=np.float32),samples[keys[1]]])
        sf.write(OUT/f"ref{i}.wav",x,24000)
        prompt=engine.create_voice_clone_prompt(ref_audio=(x,24000),ref_text="".join(t for _,t in parts),x_vector_only_mode=False)[0]
        emb=prompt.ref_spk_embedding
        prompt.ref_spk_embedding=(unit(.6*unit(emb.float())+.4*center)*emb.float().norm()).to(emb)
        prompts.append(prompt)
    audio,rate=engine.generate_voice_clone(text=[TEXT]*5,language="Japanese",voice_clone_prompt=prompts,
            temperature=.76,top_k=32,top_p=.9,do_sample=True,subtalker_dosample=True,max_new_tokens=110)
    with tempfile.TemporaryDirectory() as tmp:
        for i,x in enumerate(audio,1):
            path=Path(tmp)/"take.wav"
            sf.write(path,x,rate)
            finish([(path,"日常")],OUT/f"{i:02}.wav",.92)
            trim(OUT/f"{i:02}.wav")
            print(i,len(x)/rate,flush=True)

def preview():
    from html import escape
    from generate_dialogue import standalone_audio
    import base64, subprocess, wave
    info=read(OUT/"参考集.json")
    head='''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <style>body{max-width:730px;margin:32px auto;padding:0 16px;color:#502837;background:#fff7fb;font:16px/1.65 system-ui}
    section{background:white;padding:16px;border-radius:16px;margin:14px 0}audio,input{width:100%;box-sizing:border-box}
    input{padding:10px}summary,a{color:#974269;cursor:pointer}small{color:#785665}h2{margin:0;font-size:18px}</style>
    <script>document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>{if(a!==e.target)a.pause()}),true)</script>'''
    page=[head,'<title>伊莉雅 · 多原声试听</title><h1>伊莉雅 · 同句试听</h1>',TEXT,'<br>早上好！今天也一起加油吧！']
    tracks=[]
    for i,(title,actor,parts) in enumerate(SETS,1):
        with wave.open(str(OUT/f"{i:02}.wav")) as f:
            assert f.getframerate()==44100 and f.getnchannels()==1
            tracks.append(f.readframes(f.getnframes()))
        page.append(f'<section><h2>{i:02}　{title}</h2><audio controls src="{i:02}.wav"></audio>'
                    f'<details><summary>听本组的两段日语原声</summary><audio controls src="ref{i}.wav"></audio></details></section>')
    (OUT/"试听.html").write_text(standalone_audio("".join(page),OUT),"utf8")
    subprocess.run(["ffmpeg","-y","-v","error","-f","s16le","-ar","44100","-ac","1","-i","pipe:0",
                    "-b:a","160k",str(OUT/"01-05.mp3")],input=bytes(66150).join(tracks),check=True)
    rows=read(BANK/"转写.json")
    source=read(BANK/"来源.json")
    page=[head,'<title>伊莉雅 · 原声库</title><h1>日服原声候选库</h1>',
          f'<p>{len(rows)} 段 · 自动转写，含其他说话人。标记「入选」的片段参与了本轮音色提取。</p>',
          '''<input placeholder="搜索日文、编号或入选" oninput="document.querySelectorAll('section').forEach(s=>s.hidden=!s.textContent.toLowerCase().includes(this.value.toLowerCase()))">''']
    for name in sorted(rows,key=lambda n:(n not in info["pool"],n)):
        x=rows[name]
        data=base64.b64encode((BANK/name).read_bytes()).decode('ascii')
        mark="入选 · " if name in info["pool"] else ""
        page.append(f'<section><small>{mark}{name} · {x["seconds"]} 秒 · <a href="{escape(source[name]["url"])}">来源</a></small>'
                    f'<p>{escape(x["text"])}</p><audio controls preload="metadata" src="data:audio/mpeg;base64,{data}"></audio></section>')
    (BANK/"原声索引.html").write_text("".join(page),"utf8")

if __name__=="__main__":
    render()
    preview()
