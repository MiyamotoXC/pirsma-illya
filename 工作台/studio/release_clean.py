"""Migrate the approved 魔伊 voice bank to the shared cleanup stage without touching native audio."""
from pathlib import Path
import sys, json, hashlib, shutil
from collections import Counter
from library import BASE, ROOT, VOICE, PACKS, draft_file, read, write, publish
import gsv_pair_release as pair
import greetings
from generate_dialogue import export_dialogue
from voice_quality import clean, inspect, trim_pauses, VERSION

V=ROOT/"日语原声"
REPORT=BASE/"试听记录/同句原声对照"
HEADER=V/"开场与告别/lines.json"
assert BASE.name=="魔伊"
def samples():
    teams=read(V/"team.json")
    for role in greetings.ROLES:
        rows=read(draft_file(role))["lines"]+[x for group in teams.values() for scene in group for x in scene if x["role"]==role]
        for x in rows:
            if x.get("nativeSource") or not x.get("origin","").startswith("AI合成"):continue
            src=ROOT/x["audio"]
            dest=pair.file(role,x) if role=="kuro" else V/"GPT-SoVITS"/(role+"-04-"+VERSION)/src.name
            yield role,x["id"],x["japanese"],src,dest
        entries=read(HEADER)[role]
        for name,ja,zh,labels,path in greetings.lines(role):
            if name in greetings.NATIVE.get(role,{}):continue
            yield role,role+"."+name,ja,ROOT/entries[name]["audio"],path

def prepare():
    for role,key,text,src,dst in samples():
        if role=="kuro" or dst.exists():continue
        dst.parent.mkdir(exist_ok=True)
        clean(src,dst)

def release():
    report=[]
    updates={}
    for role,key,text,src,dst in samples():
        result=trim_pauses(dst)
        assert .45<result["seconds"]<12,(key,result)
        info=dict(audio=dst.relative_to(ROOT).as_posix(),seconds=result["seconds"],cleanup=VERSION)
        if role=="kuro":
            info.update(gsvProfile="kuro-v2/C",origin="AI合成 · GPT-SoVITS C",reference="日语原声/双人训练原声库/137-0_N031.mp3")
        updates[key]=info
        report.append(dict(role=role,id=key,ja=text,**info,**{k:v for k,v in result.items() if k!="seconds"}))
    print(Counter(x["role"] for x in report))
    assert len(updates)==len(report)==91
    files=[VOICE,V/"team.json",HEADER,PACKS/"active.json",BASE/"语音台词.txt",V/"试听.html"]+[draft_file(r) for r in greetings.ROLES]
    saved={f:f.read_bytes() for f in files}
    old=read(PACKS/"active.json")
    if not (REPORT/"降噪发布前.json").exists():
        write(REPORT/"降噪发布前.json",{str(p.relative_to(BASE)):read(p) for p in files if p.suffix==".json"})
    def refresh(rows):
        for x in rows:
            if x["id"] in updates:
                assert not x.get("nativeSource")
                x.update(updates[x["id"]])
    try:
        teams=read(V/"team.json")
        for group in teams.values():
            for scene in group:refresh(scene)
        write(V/"team.json",teams)
        catalog=read(VOICE)
        for c in catalog["characters"]:refresh(c["lines"])
        write(VOICE,catalog)
        for role in greetings.ROLES:
            d=read(draft_file(role))
            refresh(d["lines"])
            write(draft_file(role),d)
            version=publish(role)
            prev,now=[PACKS/x for x in (old[role],version)]
            before,after=[read(x/"pack.json") for x in (prev,now)]
            def sha(p):return hashlib.sha256(p.read_bytes()).digest()
            assert sha(prev/before["portrait"])==sha(now/after["portrait"])
            lines=after["character"]["lines"]
            assert [x["id"] for x in lines]==[x["id"] for x in before["character"]["lines"]]
            for x in lines:
                if x.get("nativeSource"):assert sha(prev/x["audio"])==sha(now/x["audio"])
        export_dialogue(catalog,teams)
        greetings.publish()
        write(REPORT/"音频质检.json",report)
        print(read(PACKS/"active.json"))
    except BaseException:
        for file,data in saved.items():file.write_bytes(data)
        raise

if __name__=="__main__":
    if sys.argv[1:]==["prepare"]:prepare()
    elif sys.argv[1:]==["publish"]:release()
    else:
        for r,k,t,src,dst in samples():
            if not dst.exists():print("missing",k)
            elif r=="kuro":print(k,inspect(dst)["seconds"],t)
