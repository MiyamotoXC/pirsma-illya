"""Stage and publish the native-first Kuro and Miyu sets, leaving Illya intact."""
import hashlib,json,os,sys,tempfile,wave,subprocess
from pathlib import Path
from html import escape
from library import BASE, ROOT, VOICE, PACKS, read, write, draft_file, publish
from generate_dialogue import export_dialogue,standalone_audio
from emotion import plan
from refresh_voices import duration

V=ROOT/"日语原声"
B=V/"双人训练原声库"
NAMES={"kuro":"小黑","miyu":"美游"}
PICKS={"kuro":"C","miyu":"04"}
TEAM=V/"team.json"
DEST=V/"小黑美游定稿"
BACKUP=BASE/"试听记录/小黑美游定稿前.json"
SOLO={
"kuro":"""N013 startup よろしくね！ 多多关照啦！
H030 noon お仕事行かなくていいの？それとも二人でゴロゴロする？ 不用去工作吗？还是咱俩一起偷个懒？
N062 evening 本当はまた来るかなって待ってたの。 其实我一直在等，想着你会不会再来呢。
N063 goodnight,break いいわ、のんびりとくつろいでいってね。 好啦，放松一下，慢慢休息吧。
H131 tap ちょっとだけ、肩、貸してね。 肩膀借我靠一下嘛，就一会儿。
S013 tap だって、姉の方が優秀に決まってるでしょ？ 毕竟姐姐肯定更优秀，对吧？
N012 focus_start 私もお手伝いするから、張り切っていきましょ！ 我也来帮忙，打起精神干吧！
M084 focus_end なかなかやるじゃない？ 还挺能干的嘛！
H010 birthday 誕生日おめでとう！ 生日快乐！
H020 focus_start やらなきゃいけないことがあるんでしょ？ 还有必须做的事吧？
N023 tap 寂しいからちょいちょい遊びに来てほしい、の？ 因为寂寞，所以希望我常来找你玩？
N011 tap これよこれ！こうでなくっちゃ！ 就是这个！这才对嘛！
N030 tap そうそう！そうやってマメに会いに来てくれるのポイント高いわよ！ 对啦！像这样常来看我，可是很加分的哦！
G020 focus_end うんうん、順調じゃない。 嗯嗯，进展很顺利嘛。
H140 tap ちょっと、なんか今私のママっぽい人とすれ違ったんだけど？ 等等，刚才擦肩而过的人怎么那么像我妈妈？
S012 morning うん、きっと役に立つわ。 嗯，我肯定能帮上忙的。
N031 evening 私はいつでもオッケーだから、いっぱい通ってね！ 我随时都欢迎，记得常来哦！
M020 focus_end わわ、すっごい！ 哇，好厉害！
M082 focus_end あなたの一生懸命な姿、私はここでずっと見ていたから。 你那么努力的样子，我一直都看在眼里哦。""",
"miyu":"""H031 startup では、行きましょう。 那么，出发吧。
I071 evening,focus_end お疲れ様です。 辛苦了。
H020 goodnight,break 顔に疲れが見えます。 你看起来有些累了。
I022 tap うん、なんだかちょっと楽しいみたい。 嗯，感觉好像有点开心。
I063 tap ご用がございましたら、なんなりと。 有什么需要，尽管告诉我。
H030 focus_start やるべきことがあるんですね。準備は万全でしょうか。 有要做的事吧。都准备好了吗？
H010 birthday 誕生日、おめでとうございます。 祝你生日快乐。
H090 tap 和室はないのでしょうか。畳があると落ち着くのですが。 这里有和室吗？有榻榻米的话，心里就很安稳。
H111 tap 私の知っている誰かに似ているのかもしれません。 你也许很像我认识的某个人。
H120 tap 世界にはこんなに多様な人たちがあふれていたんですね。 原来世界上有这么多形形色色的人啊。
I064 tap サファイアもお手伝いありがとう。 蓝宝石，也谢谢你来帮忙。
H134 goodnight どうか、あなたの願いが叶いますように。 希望你的愿望能够实现。
H060 tap 好きなもの、ですか？ 喜欢的东西吗？
G054 tap いつかきっと、月よりも明るく輝く星にしてみせます。 总有一天，我会让它成为比月亮还亮的星星。
H170 morning よかった、ここにはイリヤもいるんですね。 太好了，原来伊莉雅也在这里。
G010 tap こんなにもらっていいんですか？ 真的可以收下这么多吗？
G051 goodnight 一人一人の小さな願いが世界を紡いでいるんですね。 每个人小小的愿望，编织出了这个世界呢。
G052 evening 私の夜空にまた一つ大切な星が生まれました。 我的夜空中，又多了一颗珍贵的星星。"""}
KEEP={"kuro":["kuro.N013","kuro.H030"],"miyu":["miyu.I024","miyu.H031"]}
REPLIES={
"team-kuro+miyu-0-0":"H021 ほら、私も付き合ってあげるから、一緒に行こっ！ 来嘛，我陪你，一起走吧！",
"team-kuro+miyu-1-1":"N041 うん、それならオッケー！さすがね！ 嗯，那就好！真不愧是你！",
"team-kuro+miyu-3-1":"M074 オッケーオッケー、付き合ってやろうじゃないの！ 好啦好啦，我就陪你一起去吧！",
"team-illya+miyu-1-0":"H021 今が忙しい時期なのはわかりますが、休息も忘れないでください。 我知道你最近很忙，但也别忘了休息。",
"team-illya+kuro+miyu-2-0":"H020 顔に疲れが見えます。 看你们的样子，都累了吧。"}
CUT={"236H010":2.55,"236I071":.98}

def native(role,code,jp,zh,generate):
    k=("137" if role=="kuro" else "236")+code
    src=B/f"{k[:3]}-0_{code}.mp3"
    p=V/"原声优先"/f"{role}-{k}.wav"
    if generate:
        fx=(f"atrim=end={CUT[k]}," if k in CUT else "")+"loudnorm=I=-18:TP=-2:LRA=7,aresample=44100"
        subprocess.run(["ffmpeg","-v","error","-y","-i",str(src),"-af",fx,"-ac","1","-c:a","pcm_s16le",str(p)],check=True)
    return dict(japanese=jp,text=zh,nativeSource=src.relative_to(ROOT).as_posix(),origin="日服原声剪辑",
                audio=p.relative_to(ROOT).as_posix(),seconds=duration(p))

def stage(role,generate=False):
    data=read(draft_file(role))
    teams=read(TEAM)
    originals=[]
    for row in SOLO[role].splitlines():
        code,events,jp,zh=row.split(" ",3)
        originals.append(dict(id=role+".native."+code,events=events.split(","),**native(role,code,jp,zh,generate)))
    keep=[x for x in data["lines"] if x["id"] in KEEP[role] or "custom" in x["events"]]
    assert set(KEEP[role])<={x["id"] for x in keep}
    data["lines"]=keep+originals
    replies=[]
    for group in teams.values():
        for scene in group:
            for i,x in enumerate(scene):
                if x["role"]!=role:continue
                if x["id"] in REPLIES:
                    scene[i]=dict(role=role,id=x["id"],**native(role,*REPLIES[x["id"]].split(" ",2),generate))
                replies.append(scene[i])
    return data,teams,data["lines"]+replies

def speak(x):
    t=x["japanese"]
    for a,b in [("美遊","ミユ"),("射的","しゃてき"),("三人","さんにん"),("三等分","さんとうぶん"),("綿あめの屋台","わたあめのやたい"),("観覧車","かんらんしゃ"),("二人","ふたり"),("三枚","さんまい")]:
        t=t.replace(a,b)
    return t

def file(role,x):
    p=V/"GPT-SoVITS"/(role+"-"+PICKS[role]+("-clean-v1" if role=="miyu" else ""))
    p.mkdir(parents=True,exist_ok=True)
    return p/(x["id"].replace("+","_")+"-"+hashlib.sha256(speak(x).encode()).hexdigest()[:10]+".wav")

def render(role,only):
    from gsv_illya import audition
    cfg=read(BASE/("试听记录/GPT-SoVITS-"+NAMES[role])/"评分.json")
    assert cfg["preferred"]==PICKS[role]
    cfg.update(token_limit=195,token_min=11)
    for x in stage(role)[2]:
        if x.get("nativeSource") or (only and x["id"] not in only):continue
        p=file(role,x)
        if not only and duration(p):continue
        t=speak(x)
        parts=plan(t,next(iter(x.get("events",[])),""),x["text"])
        if role=="kuro":
            from emotion import PROFILES
            cfg["temperature"]=PROFILES[parts[0][1]][0]
        print(x["id"],parts,flush=True)
        phrases=[t] if len(t)<23 or min(len(a) for a,_ in parts)<6 else [a for a,_ in parts]
        phrases={
            "team-illya+kuro-0-1":["いいけど、いりや！","その大きいほう、もう自分のお皿に置いてない？"],
            "team-illya+kuro-3-0":["イリヤ！ルビーが、らんどせるから、のぞいてるよ。"],
            "team-illya+kuro+miyu-2-2":["せーの！ふふっ、三人そろうと面白いね！"],
            "team-kuro+miyu-2-0":["みゆ、夏祭りはしゃてきと、ヨーヨー、どっちから行く？"],
        }.get(x["id"],phrases)
        with tempfile.TemporaryDirectory() as td:
            clips=[]
            for phrase in phrases:
                part=Path(td)/"part.wav"
                for seed in dict.fromkeys([cfg["seed"],126,705,812,619,23,448,352,97,221]):
                    if role=="kuro":cfg["rhythm_ref"]={126:"137H021",812:"137N041"}.get(seed,cfg["reference"])
                    try:audition([cfg["reference"]],seed,phrase,part,cfg)
                    except ValueError:continue
                    if duration(part)<max(3.8,len(phrase)*.54):break
                else:
                    print("retry needed",x["id"],phrase,flush=True)
                    clips=[]
                    break
                with wave.open(str(part)) as f:clips.append(f.readframes(f.getnframes()))
            if not clips:continue
            with wave.open(str(p),"wb") as f:
                f.setparams((1,2,44100,0,"NONE","not compressed"))
                f.writeframes(bytes(10584).join(clips))

def trim():
    import numpy as np
    for role in NAMES:
        for x in stage(role)[2]:
            if x.get("nativeSource"):continue
            path=file(role,x)
            if not path.exists():continue
            with wave.open(str(path)) as f:
                assert f.getframerate()==44100 and f.getnchannels()==1
                a=np.frombuffer(f.readframes(f.getnframes()),dtype="<i2")
            z=np.flatnonzero(np.max(abs(a[:len(a)//441*441].astype(float).reshape(-1,441)),axis=1)>325)
            if len(z)<15:raise ValueError(path)
            start=max(0,z[0]-10)
            chunks=[]
            for j in np.flatnonzero(np.diff(z)>65):
                chunks.append(a[start*441:(z[j]+21)*441])
                start=z[j+1]-19
            chunks.append(a[start*441:(z[-1]+16)*441])
            # Keep the published WAV under the product folder's inherited ACL.
            with tempfile.NamedTemporaryFile(dir=path.parent,suffix=".wav",delete=False) as tmp:
                out=Path(tmp.name)
            try:
                with wave.open(str(out),"wb") as f:
                    f.setparams((1,2,44100,0,"NONE","not compressed"))
                    f.writeframes(np.concatenate(chunks).tobytes())
                out.replace(path)
            finally:
                out.unlink(missing_ok=True)

def release():
    paths=[VOICE,TEAM,PACKS/"active.json",V/"试听.html",BASE/"语音台词.txt",*(draft_file(r) for r in NAMES)]
    before={p:p.read_bytes() for p in paths}
    catalog,teams,active=map(read,paths[:3])
    drafts={}
    DEST.mkdir(exist_ok=True)
    if not BACKUP.exists():
        write(BACKUP,dict(active=active,teams=teams,catalog=catalog,drafts={r:read(draft_file(r)) for r in NAMES}))
    cards=['''<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>小黑与美游 · 正式台词</title>
    <style>body{max-width:700px;margin:32px auto;padding:0 14px;background:#fff7fb;color:#502638;font:16px/1.6 system-ui}
    section{background:white;padding:14px;border-radius:16px;margin:12px 0}audio{width:100%}small{color:#844365}nav{position:sticky;top:0;padding:12px;background:#fff7fb}</style>
    <h1>小黑与美游 · 正式台词</h1><nav><a href="#kuro">小黑 C</a>　<a href="#miyu">美游 04</a>　<label><input type="checkbox" onchange="document.querySelectorAll('.native').forEach(e=>e.hidden=this.checked)">只听合成台词</label></nav>''']
    updates={}
    for role,name in NAMES.items():
        data,_,lines=stage(role)
        take=PICKS[role]
        cfg=read(BASE/("试听记录/GPT-SoVITS-"+name)/"评分.json")
        assert cfg["preferred"]==take
        key=cfg["reference"]
        cards.append(f'<h2 id="{role}">{name} · {take}</h2>')
        clips=[]
        for i,x in enumerate(lines,1):
            native_line=bool(x.get("nativeSource"))
            kind="日语原声" if native_line else "GPT-SoVITS "+take
            if not native_line:
                p=file(role,x)
                x.update(audio=p.relative_to(ROOT).as_posix(),seconds=duration(p),origin="AI合成 · "+kind,
                         gsvProfile=role+"-v2/"+take,reference=(B/f"{key[:3]}-0_{key[3:]}.mp3").relative_to(ROOT).as_posix(),
                         emotions=[label for _,label in plan(speak(x),next(iter(x.get("events",[])),""),x["text"])])
            p=ROOT/x["audio"]
            if not .5<duration(p)<12 or "マスター" in x["japanese"]:raise ValueError(x["id"])
            with wave.open(str(p)) as f:
                clips.append(f.readframes(f.getnframes()))
            if "role" in x:updates[x["id"]]=x
            scope="组队" if "role" in x else "单人"
            css="native" if native_line else "synth"
            cards.append(f'<section class="{css}"><small>{i:02} · {scope} · {kind}</small><br>{escape(x["text"])}<br>{escape(x["japanese"])}<audio controls src="{p.relative_to(V).as_posix()}"></audio></section>')
        subprocess.run(["ffmpeg","-y","-v","error","-f","s16le","-ar","44100","-ac","1","-i","pipe:0",
                        "-b:a","160k",str(DEST/(name+take+".mp3"))],input=bytes(39000).join(clips),check=True)
        drafts[role]=data
        next(a for a in catalog["characters"] if a["id"]==role)["lines"]=[x for x in data["lines"] if "custom" not in x["events"]]
    for scenes in teams.values():
        for scene in scenes:
            for i,x in enumerate(scene):
                if x["role"] in NAMES:scene[i]=updates[x["id"]]
    cards.append('<script>document.addEventListener("play",e=>document.querySelectorAll("audio").forEach(a=>{if(a!==e.target)a.pause()}),true)</script>')
    (DEST/"试听.html").write_text(standalone_audio("".join(cards),V),"utf8")
    if any(p.read_bytes()!=buf for p,buf in before.items()):raise RuntimeError("制作期间数据已更改")
    try:
        for r,data in drafts.items():write(draft_file(r),data)
        write(VOICE,catalog)
        write(TEAM,teams)
        export_dialogue(catalog,teams)
        for r in drafts:print(publish(r))
    except Exception:
        for path,buf in before.items():path.write_bytes(buf)
        raise

if __name__=="__main__":
    assert BASE.name=="魔伊"
    if sys.argv[1]=="render":
        role=sys.argv[2]
        only=sys.argv[3:]
        sys.argv[1:]=["--role",role]
        render(role,only)
    elif sys.argv[1]=="native":
        for r in NAMES:stage(r,True)
    elif sys.argv[1]=="trim":trim()
    elif sys.argv[1]=="publish":release()
