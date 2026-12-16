"""Offline comparison for two independently trained Japanese voices."""
import base64
import html
import wave
from pathlib import Path
from library import BASE, WORKBENCH, ROOT, read

HERE=BASE/"试听记录"
SOURCES=ROOT/"日语原声/双人训练原声库"

def player(path):
    with wave.open(str(path)) as f:
        seconds=f.getnframes()/f.getframerate()
        assert seconds>0 and f.getnchannels()==1
    encoded=base64.b64encode(path.read_bytes()).decode("ascii")
    return f'<small>{seconds:.2f} 秒</small><audio controls preload="metadata" src="data:audio/wav;base64,{encoded}"></audio>'

def build():
    sections=[]
    for role,name in [("kuro","小黑"),("miyu","美游")]:
        spec=read(SOURCES/f"{role}.json")
        folder=HERE/("GPT-SoVITS-"+name)
        scores=read(folder/"评分.json")["scores"] if (folder/"评分.json").exists() else {}
        run=WORKBENCH/"GPT-SoVITS/logs"/(role+"-ja-v2")
        cards=[]
        for i,key in enumerate(spec["refs"],1):
            path=folder/f"{i:02}.wav"
            score=scores.get(f"{i:02}")
            options="".join(f'<option value="{j}"{" selected" if j==score else ""}>{j} 分</option>' for j in range(10,0,-1))
            cards.append(f'''<article><select aria-label="{name} {i:02} 评分" data-role="{role}">
              <option value="">未评分</option>{options}</select><b>{name} {i:02}</b>
              {player(path)}
              <details><summary>听参考原声</summary><p>{html.escape(spec["labels"][key])}</p>
              {player(run/f"{key}.wav")}</details></article>''')
        sections.append(f'<section class="{role}"><h2>{name}</h2>{"".join(cards)}</section>')
    page='''<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>小黑与美游 · 声线评分</title>
<style>
body{font:16px/1.6 system-ui;color:#302735;max-width:960px;margin:28px auto;padding:0 16px;background:#f9f7fb}
h1{font-size:26px;margin-bottom:6px}h2{margin:14px 0 4px}main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
.kuro{--accent:#a03158}.miyu{--accent:#60459b}h2,b,summary{color:var(--accent)}
article{border-radius:16px;margin:12px 0;padding:16px;background:white;border:1px solid #e8e2ee}
audio{width:100%;display:block;margin:12px 0}select{float:right;font:inherit;border-radius:8px;padding:2px 6px}
small{margin-left:10px;color:#705d76}summary{cursor:pointer}details{font-size:14px}
textarea{width:100%;box-sizing:border-box;border:1px solid #cabcd9;border-radius:10px;font:inherit;padding:8px}
@media(max-width:720px){main{display:block}}
</style><h1>小黑与美游 · 同句试听</h1>
おはよう！今日も一緒にがんばろうね！<br>早上好！今天也一起加油吧！
<p>每人独立评分，10 分最像。展开可听原始录音。分数仅在当前页面有效，请复制后发回对话。</p>
<main>'''+''.join(sections)+'''</main>
<label>评分汇总<textarea rows="3" readonly onclick="this.select()"></textarea></label>
<script>
document.addEventListener('play',e=>document.querySelectorAll('audio').forEach(a=>{if(a!==e.target)a.pause()}),true);
function update(){
 document.querySelector('textarea').value=Array.from(document.querySelectorAll('section'),s=>
 s.querySelector('h2').textContent+'  '+Array.from(s.querySelectorAll('select'),(el,i)=>'0'+(i+1)+' '+(el.value||'—')).join('，')).join('\\n')
}
document.addEventListener('change',update);update()
</script></html>'''
    (HERE/"小黑美游同句评分.html").write_text(page,"utf8")

if __name__=="__main__":build()
