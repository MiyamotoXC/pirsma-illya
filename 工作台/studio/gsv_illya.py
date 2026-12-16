"""Local Japanese GPT-SoVITS v2 microbatch training and audition."""
import os, sys, json, random, gc, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
GSV=ROOT/"工作台/GPT-SoVITS"
BASE=ROOT/"产品/魔伊"
ROLE="illya"
if sys.argv[1:2]==["--role"]:
    ROLE=sys.argv[2]
    del sys.argv[1:3]
NAME={"illya":"伊莉雅","kuro":"小黑","miyu":"美游"}[ROLE]
BANK=BASE/"素材库/日语原声"/("伊莉雅原声库" if ROLE=="illya" else "双人训练原声库")
OUT=BASE/("试听记录/GPT-SoVITS-"+NAME)
RUN=GSV/f"logs/{ROLE}-ja-v2"
PRE=GSV/"GPT_SoVITS/pretrained_models"
V2=PRE/"gsv-v2final-pretrained"
os.chdir(GSV)
os.environ["MPLCONFIGDIR"]=str(GSV/".mpl")
sys.path[:0]=[str(GSV),str(GSV/"GPT_SoVITS")]
os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",version="v2")
import torch, numpy as np, soundfile as sf
from torch.nn import functional as F
from text import japanese,cleaned_text_to_sequence
from module.models import SynthesizerTrn,MultiPeriodDiscriminator
from module.mel_processing import spectrogram_torch,mel_spectrogram_torch
from module.losses import feature_loss,generator_loss,discriminator_loss,kl_loss
from AR.models.t2s_model import Text2SemanticDecoder
torch.set_num_threads(4)
DEVICE="cpu" if os.getenv("GSV_CPU_INFER")=="1" and "--train" not in sys.argv else "cuda"
if DEVICE=="cpu":torch.set_num_threads(2)
torch.set_float32_matmul_precision("high")
torch.manual_seed(2026)
random.seed(2026)
RUN.mkdir(parents=True,exist_ok=True)
OUT.mkdir(parents=True,exist_ok=True)
TEXT="おはよう！今日も一緒にがんばろうね！"
REFS=["136H060","136H061","136G043","286H110","136H011"]
LABELS="""136H011 ルビーと一緒にバースデーケーキ作ったよ！食べて食べて！
136H020 何かイベントやってるみたいだよ。私も行ってみたいな。
136H031 でも、まだまだお仕事あるんだよね。
136H032 頑張って！私も応援するから！
136H060 私は、夏が好き！夏生まれだからかなあ。
136H061 おっきな入道雲を見てると、走り出したくなっちゃうよね。
136H160 あれ？今ママの声しなかった？
136H180 うわあ、もうもう感激だよ！
136H181 美遊と肩を並べて戦えるなんて！
136H183 嬉しいなあ、素敵だなあ！
136G020 なんだか少し、体が軽くなったみたい。
136G021 ちゃんと成長してるんだね、私。
136G030 やったね、変身完了！
136G043 これからももっともっと頑張るからね！
136S011 一応、魔法少女やってます、はい。
136S013 でも、精一杯頑張ります！
286H101 もちろん！もう終わらせたよ！
286H110 いっぱい遊ぶためには、何より健康大事！
286H111 ちゃんと毎朝ラジオ体操しなきゃね！
286H112 あ、スタンプカード作ったから、ハンコください！
286H132 ううん、無理してるわけじゃないよ。
286H134 ほんと、夢みたいに毎日楽しくて。
286H061 あ、あとはあれ食べたい！
286H083 この夏の間に、みんなとたっくさん思い出を作りたい！
286H084 どれかひとつなんて決められないよ！
286H180 見て見て、みゆ！この水着どうかな？
286H183 今度みゆの水着も用意してくるからね！
286H190 すべてをいったん忘れて、遊びまくるぞ！
286S016 夏休みの楽しい思い出、いっぱい作ろうね！
286H071 大丈夫です！だいたい何でも食べられます！""".replace("美遊","みゆ")
labels=dict(x.split(" ",1) for x in LABELS.splitlines())
if ROLE!="illya":
    spec=json.loads((BANK/f"{ROLE}.json").read_text("utf8"))
    REFS=spec["refs"]
    labels=spec["labels"]
    assert all(k.startswith({"kuro":"137","miyu":"236"}[ROLE]) for k in labels)
    assert len(set(REFS))==5 and set(REFS)<=labels.keys() and len(labels)%3==0

def phones(t):
    from text.cleaner import clean_text
    p,_,_=clean_text(t,"ja","v2")
    return torch.tensor([cleaned_text_to_sequence(p,"v2")],device=DEVICE)

def load(p):
    return torch.load(p,map_location="cpu",weights_only=True)

def gen(path):
    ck=load(path)
    cfg=ck["config"]
    cfg["model"]["version"]="v2"
    g=SynthesizerTrn(1025,32,n_speakers=300,**cfg["model"])
    g.load_state_dict(ck["weight"])
    return g.to(DEVICE),cfg

def save(model,cfg,file):
    weights={k:(v.half() if v.is_floating_point() else v).cpu() for k,v in model.state_dict().items()}
    torch.save(dict(weight=weights,config=cfg,info=ROLE+" Japanese v2"),RUN/file)

def prepare():
    from transformers import HubertModel
    import scipy.signal
    hub=HubertModel.from_pretrained(PRE/"chinese-hubert-base",local_files_only=True).cuda().eval()
    g,_=gen(V2/"s2G2333k.pth")
    g.eval()
    rows={}
    index=[]
    for key,txt in labels.items():
        src=BANK/f"{key[:3]}-0_{key[3:]}.mp3"
        x,sr=sf.read(src,dtype="float32")
        if x.ndim>1:x=x.mean(1)
        x=scipy.signal.resample_poly(x,32000,sr)
        nz=np.flatnonzero(np.abs(x)>.012)
        x=x[max(0,nz[0]-3200):nz[-1]+4800]
        x=x/max(.1,float(abs(x).max()))*.89
        x=np.pad(x,(0,(-len(x))%1280))
        wav=torch.from_numpy(x).cuda()[None]
        sf.write(RUN/(key+".wav"),x,32000)
        with torch.no_grad():
            ssl=hub(torch.from_numpy(scipy.signal.resample_poly(x,1,2)).cuda()[None]).last_hidden_state.transpose(1,2)
            spec=spectrogram_torch(wav,2048,32000,640,2048)
            ssl=F.pad(ssl,(0,spec.size(-1)-ssl.size(-1)),mode="replicate")
            codes=g.extract_latent(ssl)[:,0,:].long()
        rows[key]=tuple(z.cpu() for z in (wav,ssl,spec,phones(txt),codes))
        index.append(dict(id=key,source=src.name,sha256=hashlib.sha256(src.read_bytes()).hexdigest(),text=txt,seconds=len(x)/32000))
    (RUN/"dataset.json").write_text(json.dumps(index,ensure_ascii=False,indent=2),"utf8")
    torch.save(rows,RUN/"data.pt")
    print("prepared",len(rows),sum(r["seconds"] for r in index),flush=True)

def length(t):
    return torch.tensor([t.size(-1)],device=t.device)

def mel(x):
    return mel_spectrogram_torch(x.float().squeeze(1),2048,128,32000,640,2048,0,None)

def train_voice(epochs=4):
    data=load(RUN/"data.pt")
    g,cfg=gen(V2/"s2G2333k.pth")
    d=MultiPeriodDiscriminator()
    d.load_state_dict(load(V2/"s2D2333k.pth")["weight"])
    d.cuda()
    og=torch.optim.AdamW(g.parameters(),lr=2e-5,betas=(.8,.99))
    od=torch.optim.AdamW(d.parameters(),lr=1e-5,betas=(.8,.99))
    keys=list(data)
    for ep in range(1,epochs+1):
        random.shuffle(keys)
        losses=[]
        for key in keys:
            wav,ssl,spec,ph,_=[t.cuda() for t in data[key]]
            og.zero_grad(set_to_none=True)
            od.zero_grad(set_to_none=True)
            out,_,ix,_,mask,(_,zp,mp,lp,_,lq),_=g(ssl,spec,length(spec),ph,length(ph))
            start=ix.item()*640
            real=wav[:,None,start:start+out.size(2)]
            dr,dg,_,_=d(real,out.detach())
            ld=discriminator_loss(dr,dg)[0]
            ld.backward()
            torch.nn.utils.clip_grad_norm_(d.parameters(),100,error_if_nonfinite=True)
            od.step()
            d.requires_grad_(False)
            _,dg,fr,fg=d(real,out)
            lm=F.l1_loss(mel(real),mel(out))
            loss=45*lm+kl_loss(zp,lq,mp,lp,mask)+feature_loss(fr,fg)+generator_loss(dg)[0]
            loss.backward()
            torch.nn.utils.clip_grad_norm_(g.parameters(),100,error_if_nonfinite=True)
            og.step()
            d.requires_grad_(True)
            losses.append(lm.item())
        print("SoVITS",ep,"mel",np.mean(losses),"peak MB",torch.cuda.max_memory_allocated()//1048576,flush=True)
        save(g,cfg,ROLE+"-v2.pth")

def semantic(path):
    ck=load(path)
    m=Text2SemanticDecoder(config=ck["config"],top_k=3)
    m.load_state_dict({k.removeprefix("model."):v for k,v in ck["weight"].items()})
    return m.to(DEVICE),ck["config"]

def train_gpt(epochs=5):
    data=load(RUN/"data.pt")
    m,cfg=semantic(next(V2.glob("*.ckpt")))
    opt=torch.optim.AdamW(m.parameters(),lr=8e-6,betas=(.9,.95))
    keys=list(data)
    for ep in range(1,epochs+1):
        random.shuffle(keys)
        losses=[]
        opt.zero_grad(set_to_none=True)
        for i,k in enumerate(keys,1):
            ph,codes=[t.cuda() for t in data[k][-2:]]
            loss,acc=m.forward_old(ph,length(ph),codes,length(codes),torch.zeros(1,1024,ph.size(-1),device="cuda"))
            loss=loss/(codes.size(-1)+1)
            (loss/3).backward()
            losses.append(loss.item())
            if i%3==0:
                torch.nn.utils.clip_grad_norm_(m.parameters(),1,error_if_nonfinite=True)
                opt.step()
                opt.zero_grad(set_to_none=True)
        print("GPT",ep,"cross entropy",np.mean(losses),flush=True)
        torch.save(dict(weight={"model."+k:v.half().cpu() for k,v in m.state_dict().items()},config=cfg,info=f"{ROLE} e{ep}"),RUN/(ROLE+"-v2.ckpt"))

from functools import lru_cache
@lru_cache(maxsize=1)
def trained():
    g,_=gen(RUN/(ROLE+"-v2.pth"))
    m,_=semantic(RUN/(ROLE+"-v2.ckpt"))
    return g.eval(),m.eval(),load(RUN/"data.pt")

@torch.no_grad()
def audition(refs=REFS,seed=705,text=TEXT,output=None,profile=None):
    profile=profile or {}
    import subprocess
    g,m,data=trained()
    target=phones(text)
    from voice_quality import FILTER, trim_pauses
    for key in refs:
        if key not in data:raise ValueError("unknown reference: "+key)
        i=REFS.index(key)+1 if key in REFS else len(REFS)+1
        torch.manual_seed(126 if ROLE=="illya" and i==4 and seed==705 else seed)
        # Keep the selected speaker spectrum even when a long line needs a different rhythm cue.
        spec=data[key][2].to(DEVICE)
        ph,codes=[t.to(DEVICE) for t in data[profile.get("rhythm_ref",key)][3:]]
        joined=torch.cat((ph,target),dim=1)
        limit=profile.get("token_limit",155)
        y,n=m.infer_panel(joined,length(joined),codes,torch.zeros(1,1024,joined.size(1),device=DEVICE),
                          top_k=profile.get("top_k",12),top_p=profile.get("top_p",.92),
                          temperature=profile.get("temperature",.85),early_stop_num=limit)
        if not profile.get("token_min",20)<n<limit:raise ValueError((key,n))
        audio=g.decode(y[:,-n:].unsqueeze(0),target,spec,speed=profile.get("speed",.92))[0,0].cpu().numpy()
        if not np.isfinite(audio).all() or np.max(abs(audio))<.01:raise ValueError("invalid audio")
        subprocess.run(["ffmpeg","-y","-v","error","-f","f32le","-ar","32000","-ac","1","-i","pipe:0",
                        "-af",FILTER,"-c:a","pcm_s16le",str(output or OUT/f"{i:02}.wav")],
                       input=audio.tobytes(),check=True)
        trim_pauses(output or OUT/f"{i:02}.wav")
        print(i,key,n,len(audio)/32000,flush=True)

def preferred(text,output=None):
    profile=json.loads((OUT/"评分.json").read_text("utf8"))
    ref=profile["reference"]
    assert ref in trained()[2]
    path=output or OUT/("试读-"+hashlib.sha256(text.encode()).hexdigest()[:12]+".wav")
    from emotion import plan, PROFILES
    label=plan(text,style="upbeat" if ROLE=="illya" else "")[0][1]
    if ROLE=="kuro":profile["temperature"]=PROFILES[label][0]
    for rhythm,seed in [(ref,profile["seed"])]+([("137N041",812),("137H021",126)] if ROLE=="kuro" else []):
        try:
            audition([ref],seed,text,path,dict(profile,rhythm_ref=rhythm))
            break
        except ValueError:
            if ROLE!="kuro" or rhythm=="137H021":raise
    print(path)

def preview():
    import subprocess, base64, wave
    def player(path):
        with wave.open(str(path)) as f:
            seconds=f.getnframes()/f.getframerate()
        data=base64.b64encode(path.read_bytes()).decode("ascii")
        return f'<small>{seconds:.2f} 秒</small><audio controls preload="metadata" src="data:audio/wav;base64,{data}"></audio>'
    html=['''<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>伊莉雅 · GPT-SoVITS 同句评分</title>
    <style>body{max-width:680px;margin:32px auto;padding:0 16px;background:#fcf6f8;color:#44243a;font:16px/1.55 system-ui}
    article{border:1px solid #f3dfe9;background:white;padding:18px;margin:16px 0;border-radius:18px}
    b{font-size:22px;color:#a33968}small{margin-left:15px;color:#785969}audio{display:block;width:100%;margin:10px 0}
    summary{cursor:pointer;color:#a33968}select{float:right;font:inherit;padding:4px 12px;border-radius:8px}input{padding:10px;width:100%;box-sizing:border-box}</style>
    <small>GPT-SoVITS v2　/　伊莉雅日语微调</small><h1>同句试听 · 音色评分</h1>
    おはよう！今日も一緒にがんばろうね！<br>早上好！今天也一起加油吧！
    <p>只按声音像不像评分，10 分最像。可展开对比原声，评分仅保存在当前页面。</p>''']
    html[0]=html[0].replace("伊莉雅",NAME)
    scores=json.loads((OUT/"评分.json").read_text("utf8"))["scores"] if (OUT/"评分.json").exists() else {}
    clips=[]
    for i,key in enumerate(REFS,1):
        path=OUT/f"{i:02}.wav"
        with wave.open(str(path)) as f:
            assert f.getframerate()==44100 and f.getnchannels()==1
            clips.append(f.readframes(f.getnframes()))
        score=scores.get(f"{i:02}")
        opts="".join(f"<option value='{n}'{' selected' if n==score else ''}>{n} 分</option>" for n in range(10,0,-1))
        html.append(f'<article><select aria-label="样本{i}音色评分"><option value="">未评分</option>{opts}</select>'
                    f'<b>{i:02}</b>{player(path)}<details><summary>对比日语原声</summary>{labels[key]}'
                    f'{player(RUN/(key+".wav"))}</details></article>')
    html.append('''<label>复制评分发回对话<input readonly placeholder="选择分数后自动汇总" onclick="this.select()"></label>
    <script>document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>{if(a!==e.target)a.pause()}),true);
    document.addEventListener('change',()=>document.querySelector('input').value=Array.from(document.querySelectorAll('select'),
    (s,i)=>'0'+(i+1)+' '+(s.value||'—')).join('，'))</script></html>''')
    (OUT/"试听评分.html").write_text("".join(html),"utf8")
    subprocess.run(["ffmpeg","-y","-v","error","-f","s16le","-ar","44100","-ac","1","-i","pipe:0",
                    "-b:a","160k",str(OUT/"01-05.mp3")],input=bytes(66150).join(clips),check=True)

if __name__=="__main__":
    if sys.argv[1:]==["--train"]:
        for fn in (prepare,train_voice,train_gpt):
            fn()
            gc.collect()
            torch.cuda.empty_cache()
    elif len(sys.argv) in (3,4) and sys.argv[1]=="--speak":
        preferred(sys.argv[2],Path(sys.argv[3]) if len(sys.argv)==4 else None)
    elif sys.argv[1:]==["--preview"]:
        preview()
    elif sys.argv[1:]==["--audition"]:
        if ROLE=="miyu":
            for ref in REFS:
                for seed in [126,246,705,812]:
                    try:
                        audition([ref],seed)
                        break
                    except ValueError:
                        if seed==812:raise
        else:
            audition()
        preview()
    else:
        raise SystemExit("Use --train, --audition or --preview")
