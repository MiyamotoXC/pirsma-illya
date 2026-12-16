"""Build reusable local greeting WAVs with the approved per-role GPT-SoVITS presets."""
import sys,os,json,wave,hashlib
from pathlib import Path
from emotion import plan,PROFILES
ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'产品/魔伊'
ASSETS=BASE/'素材库'
OUT=ASSETS/'日语原声/开场与告别'
OUT.mkdir(exist_ok=True)
ROLES={'illya':'伊莉雅','kuro':'小黑','miyu':'美游'}
# Use reviewed, already-cut native clips. Raw recordings can contain game-only forms of address.
NATIVE={
    "illya":{"morning":"286H120","evening":"136H030","summer":"136H060","late":"286H131","bye_night":"286H135"},
    "kuro":{"noon":"N062","weekend":"N063","bye":"N031"},
}
def lines(role):
    i=list(ROLES).index(role)*2+1
    for row in Path(__file__).with_name("greeting_lines.tsv").read_text("utf8").splitlines():
        data=row.split("\t")
        assert len(data)==7,row
        name,ja,zh=data[0],data[i],data[i+1]
        labels=[label for _,label in plan(ja,name,zh,"upbeat" if role=="illya" else "")]
        version="C-clean-v1" if role=="kuro" else "clean-v1"
        yield name,ja,zh,labels,OUT/f"{role}-{name}-{hashlib.sha256(ja.encode()).hexdigest()[:8]}-{version}.wav"

def duration(path):
    import array
    with wave.open(str(path)) as src:
        if src.getparams()[:3]!=(1,2,44100):return 0
        raw=array.array('h',src.readframes(src.getnframes()))
        if not raw or max(raw)<1200:return 0
        return len(raw)/44100

def render(role):
    cfg=json.loads((BASE/'试听记录'/('GPT-SoVITS-'+ROLES[role])/'评分.json').read_text('utf8'))
    os.environ["GSV_CPU_INFER"]="1" if cfg.get("device")=="cpu" else "0"
    sys.argv=["greetings.py","--role",role]
    import gsv_illya as voice
    assert voice.ROLE==role
    models=voice.trained()
    voice.trained=lambda:models
    for name,ja,zh,labels,path in lines(role):
        if name in NATIVE.get(role,{}) or (path.exists() and duration(path)):continue
        tmp=path.with_suffix(".part.wav")
        style=PROFILES[labels[0]]
        params=dict(cfg,token_min=10,token_limit=180,speed=cfg["speed"]*style[2],temperature=.7*cfg["temperature"]+.3*style[0])
        if role=="kuro":params.update(speed=cfg["speed"],temperature=style[0])
        print(role,name,ja,flush=True)
        for seed in dict.fromkeys([cfg["seed"],126,705,812,619,23,448,352]):
            if role=="kuro":params["rhythm_ref"]={126:"137H021",812:"137N041"}.get(seed,cfg["reference"])
            try:voice.audition([cfg["reference"]],seed,ja,tmp,params)
            except ValueError:continue
            if max(.85,len(ja)*.073)<duration(tmp)<min(6.5,max(3.7,len(ja)*.34)):
                tmp.replace(path)
                break
        else:print("FAILED",name,flush=True)
        tmp.unlink(missing_ok=True)
def publish():
    entries={}
    catalog=json.loads((OUT.parent/"catalog.json").read_text("utf8"))
    native={x["id"]:x for person in catalog["characters"] for x in person["lines"] if x.get("nativeSource")}
    marker="【启动与退出 · 情境语音】"
    txt=BASE/"语音台词.txt"
    summary=txt.read_text("utf-8-sig").split(marker)[0].rstrip()+"\n\n"+marker+"\n"
    for role,person in ROLES.items():
        entries[role]={}
        for name,ja,zh,labels,path in lines(role):
            key=NATIVE.get(role,{}).get(name)
            if key:
                line=native[f"{role}.native.{key}"]
                ja,zh,path=line["japanese"],line["text"],ASSETS/line["audio"]
                labels=[label for _,label in plan(ja,name,zh)]
            seconds=duration(path)
            assert seconds>0,path
            audio=path.relative_to(ASSETS).as_posix()
            entries[role][name]=dict(id=role+"."+name,text=zh,japanese=ja,audio=audio,seconds=round(seconds,3),emotions=labels)
            if key:
                entries[role][name]["nativeId"]=line["id"]
            else:
                from voice_quality import VERSION,inspect
                inspect(path)
                entries[role][name].update(cleanup=VERSION,gsvProfile=role+"-v2/"+("C" if role=="kuro" else "04"))
            summary+=f"\n{person} ｜ {name}\n  日文 {ja}\n  中文 {zh}\n  音频 {audio}\n"
    (OUT/"lines.json").write_text(json.dumps(entries,ensure_ascii=False,indent=2),"utf8")
    txt.write_text(summary,"utf-8-sig")
    if (OUT.parent/"星光特技/lines.json").exists():
        import spell_voices
        spell_voices.publish()
if __name__=="__main__":
    if sys.argv[1]=="publish":publish()
    else:render(sys.argv[1])
