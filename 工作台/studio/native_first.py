"""Publish reviewed Japanese recordings for the Illya product only."""
import subprocess
from library import BASE, ROOT, PACKS, VOICE, draft_file, publish, read, write
from generate_dialogue import export_dialogue
from refresh_voices import duration

V = ROOT / "日语原声"
BANK = V / "伊莉雅原声库"
OUT = V / "原声优先"
SOLO = """286H120 morning,startup おはよう！今日は何するか、もう決めた？ 早上好！今天要做什么，已经决定了吗？
286H111 morning ちゃんと毎朝ラジオ体操しなきゃね！ 每天早上都得好好做广播体操呢！
286H061 noon あ、あとはあれ食べたーい！ 啊，我还想吃那个！
286H071 noon 大丈夫です！だいたい何でも食べられます！ 没问题！我几乎什么都能吃！
136H030 evening,focus_end お疲れ様です！ 辛苦啦！
286H135 evening,goodnight 明日も、遊ぼうね。 明天也一起玩吧。
286H131 goodnight ね、寝てないよ。まだまだ眠くないもん。大丈夫。 我、我没睡着啊。还一点都不困呢，没事的。
136H032 focus_start 頑張って！私も応援するから！ 加油！我也会为你打气的！
136G043 focus_start,tap これからももっともっと頑張るからね！ 今后我也会更加努力的！
286G110 break,focus_end ありがとう！これでいっぱい休めるよ！ 谢谢！这下可以好好休息啦！
136H010 birthday お誕生日おめでとう！ 生日快乐！
136H060 tap 私は夏が好き！夏生まれだからかなぁ。 我喜欢夏天！也许因为我是在夏天出生的吧。
136H061 tap おっきな入道雲を見てると、走り出したくなっちゃうよね。 看到那么大的积雨云，就忍不住想跑起来呢。
136H160 tap あれ？今ママの声しなかった？ 咦？刚才是不是听见妈妈的声音了？
136G030 tap やったね、変身完了！ 太好了，变身完成！
136H183 tap 嬉しいなぁ、素敵だなぁ！ 好开心啊，真好啊！
136G020 tap なんだか少し、体が軽くなったみたい。 总觉得身体好像轻了一点。
136G021 tap ちゃんと成長してるんだね、私。 原来我真的有在长大呀。
286H083 tap この夏の間に、みんなとたっくさん思い出を作りたい！ 这个夏天，我想和大家一起留下好多好多回忆！
286H110 tap いっぱい遊ぶためには、何より健康大事！ 要想玩个痛快，最重要的就是身体健康！
286S016 tap,startup 夏休みの楽しい思い出、いっぱい作ろうね！ 一起创造好多快乐的暑假回忆吧！"""
TEAM = {
    "team-illya+kuro-3-1": ("136H090","んー、ルビー、何かいい暇つぶしなーい？","唔，红宝石，有什么消磨时间的好办法吗？"),
    "team-illya+miyu-1-1": ("286H182","えへへ、ありがとう！","嘿嘿，谢谢！"),
    "team-illya+kuro+miyu-0-0": ("136H011","ルビーと一緒にバースデーケーキ作ったよ！食べて食べて！","我和红宝石一起做了生日蛋糕！快尝尝，快尝尝！"),
}
CUTS = {
    "286H120": "atrim=end=0.56,afade=t=out:st=0.51:d=0.05,apad=pad_dur=0.23[a];[0:a]atrim=start=1.86:end=3.94,asetpts=PTS-STARTPTS[b];[a][b]concat=n=2:v=0:a=1",
    "136H010": "atrim=end=1.83",
    "286H135": "atrim=end=3.33",
}


def recording(code, jp, zh):
    src=BANK/f"{code[:3]}-0_{code[3:]}.mp3"
    target=OUT/f"illya-{code}.wav"
    effects=CUTS.get(code,"anull")+",loudnorm=I=-18:TP=-2:LRA=7,aresample=44100"
    subprocess.run(["ffmpeg","-v","error","-y","-i",str(src),"-filter_complex",effects,
                    "-ac","1","-c:a","pcm_s16le",str(target)],check=True)
    assert duration(target)>0.5
    return dict(japanese=jp,text=zh,nativeSource=src.relative_to(ROOT).as_posix(),
                origin="日服原声剪辑",seconds=duration(target),audio=target.relative_to(ROOT).as_posix())


def main():
    if BASE.name!="魔伊": raise ValueError("仅用于魔伊")
    OUT.mkdir(exist_ok=True)
    team=V/"team.json"
    draft=draft_file("illya")
    paths=[draft,VOICE,team,PACKS/"active.json",V/"试听.html",BASE/"语音台词.txt"]
    old={p:p.read_bytes() for p in paths}
    data,catalog,teams=map(read,paths[:3])
    backup=BASE/"试听记录/原声切换前.json"
    if not backup.exists():
        write(backup,dict(draft=data,catalog=catalog,teams=teams,active=read(paths[3])))
    lines=[]
    for row in SOLO.splitlines():
        code,events,jp,zh=row.split(" ",3)
        lines.append(dict(id="illya.native."+code,events=events.split(","),**recording(code,jp,zh)))
    actor=next(a for a in catalog["characters"] if a["id"]=="illya")
    prior={x["id"] for x in actor["lines"]}
    data["lines"]=lines+[x for x in data["lines"] if x["id"] not in prior or "custom" in x["events"]]
    actor["lines"]=lines
    catalog["source"]="日服原声剪辑与本地合成台词，详见各条 origin"
    for scenes in teams.values():
        for scene in scenes:
            for i,x in enumerate(scene):
                if x["id"] in TEAM and x["role"]=="illya":
                    scene[i]=dict(id=x["id"],role="illya",**recording(*TEAM[x["id"]]))
    if any(p.read_bytes()!=old[p] for p in paths): raise RuntimeError("文件被修改")
    try:
        write(draft,data)
        write(VOICE,catalog)
        write(team,teams)
        export_dialogue(catalog,teams)
        print(publish("illya"))
    except Exception:
        for p,content in old.items():p.write_bytes(content)
        raise

if __name__=="__main__":
    main()
