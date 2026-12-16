"""Build the three local special-action cues. Preserve all reviewed lines."""
import sys,os,json,subprocess,hashlib
from pathlib import Path
from voice_quality import inspect, VERSION
from emotion import plan,PROFILES
base=Path(__file__).resolve().parents[2]/"产品/魔伊"
assets=base/"素材库"
folder=assets/"日语原声/星光特技"
folder.mkdir(exist_ok=True)
lines={
 "illya":("伊莉雅","いくよ！ ショット！","要上了！发射！",""),
 "miyu":("美游","サファイア、魔力集中。シュート！","蓝宝石，集中魔力。发射！","サファイア、魔力集中。シュート！"),
 "kuro":("小黑","トレース・オン！","投影，开始！","トレースオン！")}
def render(role):
    name,ja,zh,text=lines[role]
    path=folder/(role+".wav")
    if role=="illya":
        source=assets/"日语原声/伊莉雅原声库/136-0_B410.mp3"
        subprocess.run(["ffmpeg","-y","-v","error","-i",str(source),"-af","loudnorm=I=-18:TP=-2:LRA=7","-ar","44100","-ac","1",str(path)],check=True)
        return
    cfg=json.loads((base/("试听记录/GPT-SoVITS-"+name)/"评分.json").read_text("utf8"))
    os.environ["GSV_CPU_INFER"]="1" if cfg.get("device")=="cpu" else "0"
    sys.argv=["spell_voices.py","--role",role]
    import gsv_illya as voice
    emotions=plan(text)
    for i,seed in enumerate([cfg["seed"],812,619,352,448]):
        params=dict(cfg,token_min=19,token_limit=129,temperature=PROFILES[emotions[-1][1]][0])
        if role=="kuro" and i>0:params["rhythm_ref"]=["137N041","137H021","137N012","137N030"][i-1]
        try:
            p=folder/f"{role}-{i}.wav"
            voice.audition([cfg["reference"]],seed,text,p,params)
            print(p,inspect(p))
        except ValueError:continue

def publish():
    entries={}
    txt=base/"语音台词.txt"
    marker="【散步 · 星光特技】"
    summary=txt.read_text("utf-8-sig").split(marker)[0].rstrip()+"\n\n"+marker+"\n"
    for role,(name,ja,zh,_) in lines.items():
        p=folder/(role+".wav")
        item=dict(id=role+".magic",japanese=ja,text=zh,seconds=inspect(p)["seconds"],audio=p.relative_to(assets).as_posix())
        if role=="illya":item["nativeSource"]="日语原声/伊莉雅原声库/136-0_B410.mp3"
        else:item.update(cleanup=VERSION,gsvProfile="kuro-v2/C" if role=="kuro" else "miyu-v2/04")
        entries[role]=item
        summary+=f"\n{name}\n  日文 {ja}\n  中文 {zh}\n  音频 {item['audio']}\n"
    (folder/"lines.json").write_text(json.dumps(entries,ensure_ascii=False,indent=2),"utf8")
    txt.write_text(summary,"utf-8-sig")

if __name__=="__main__":
    if sys.argv[1]=="publish":publish()
    else:render(sys.argv[1])
