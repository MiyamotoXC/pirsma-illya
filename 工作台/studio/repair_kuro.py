"""Retry only missing or flagged Kuro takes. Speaker spectrum always uses the selected C reference."""
import sys, wave
from tempfile import TemporaryDirectory
from release_clean import *
from emotion import plan, PROFILES
from gsv_illya import audition,ROLE
assert ROLE=="kuro"
cfg=read(BASE/"试听记录/GPT-SoVITS-小黑/评分.json")
assert cfg["reference"]=="137N031"
replace={
    "kuro.late":"あら、こんな時間まで、おきてたの？",
    "kuro.N013":"おはよ！イリヤより先に起きたんだからね！",
    "team-illya+kuro-0-1":"いいけど、いりや！その大きいほう、もう自分のおさらに置いてない？",
    "team-illya+kuro-1-0":"いりや！今のウインク、ちゃんと見てた？",
    "team-illya+kuro-3-0":"イリヤ、ルビーがランドセルから、のぞいてるよ！",
    "team-kuro+miyu-2-0":"みゆ、夏祭りはしゃてきとヨーヨー、どっちから行く？",
    "team-illya+kuro+miyu-0-1":"賛成！イリヤ、今度こそさんとうぶんね！",
    "team-illya+kuro+miyu-3-1":"押さない押さない！ほら、みゆもこっち！",
}
for r,key,text,src,path in samples():
    if r!="kuro":continue
    if sys.argv[1:]:
        if key not in sys.argv[1:]:continue
    elif path.exists():continue
    phrase=replace.get(key,text)
    print(key,phrase,flush=True)
    emotion=plan(phrase)[0][1]
    for rhythm,seed in [("137N041",812),("137H021",126),("137N012",705),("137N030",352),("137N062",23),("137S013",448)]:
        params=dict(cfg,rhythm_ref=rhythm,temperature=PROFILES[emotion][0],token_min=10,token_limit=min(190,max(100,len(phrase)*7)))
        tmp=path.with_suffix(".retry.wav")
        try:
            audition([cfg["reference"]],seed,phrase,tmp,params)
            if not max(.85,len(phrase)*.075)<inspect(tmp)["seconds"]<max(3.6,len(phrase)*.31):continue
            tmp.replace(path)
            print("accepted",key,rhythm,seed,flush=True)
            break
        except ValueError:continue
        finally:tmp.unlink(missing_ok=True)
    else:print("FAILED",key,flush=True)
