"""Compare held-out native lines with the current preset and alternate full-sentence prompts."""
import sys, json, shutil
from pathlib import Path
from emotion import plan, PROFILES
import gsv_illya as g

def main():
    role=g.ROLE
    sample, alternatives={
        "illya":("286H120",["286H111","136H032","286S016"]),
        "kuro":("137H020",["137N031","137N041","137H012"]),
    }[role]
    out=g.BASE/"试听记录/同句原声对照"
    out.mkdir(exist_ok=True,parents=True)
    native=g.BASE/f"素材库/日语原声/原声优先/{role}-{sample}.wav"
    shutil.copyfile(native,out/f"{role}-00.wav")
    active=g.BASE/"角色包"
    key=json.loads((active/"active.json").read_text("utf8"))[role]
    lines=json.loads((active/key/"pack.json").read_text("utf8"))["character"]["lines"]
    line=next(x for x in lines if x["id"].endswith(sample[3:]))
    text=line["japanese"]
    cfg=json.loads((g.OUT/"评分.json").read_text("utf8"))
    labels=plan(text,"",line["text"],"upbeat" if role=="illya" else "")
    temp=PROFILES[labels[0][1]][0]
    data=g.trained()[2]
    assert sample not in data
    g.REFS.extend(k for k in alternatives if k not in g.REFS)
    results=[]
    for i,ref in enumerate([cfg["reference"]]*2+alternatives,1):
        path=out/f"{role}-{i:02}.wav"
        profile=dict(cfg,token_min=9,token_limit=170)
        if i>1:
            profile.update(speed=1.0,temperature=temp,top_k=9,top_p=.90)
        for seed in dict.fromkeys([cfg["seed"],812,619]):
            try:
                g.audition([ref],seed,text,path,profile)
            except ValueError:
                continue
            break
        else:
            raise RuntimeError(path)
        results.append(dict(take=i,ref=ref,seed=seed,speed=profile["speed"],temperature=profile["temperature"]))
    (out/f"{role}.json").write_text(json.dumps(dict(text=text,zh=line["text"],labels=labels,takes=results),ensure_ascii=False,indent=2),"utf8")

if __name__=="__main__":
    main()
