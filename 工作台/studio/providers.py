"""Network and generation adapters. Public source URLs and failed items stay in the draft."""
import concurrent.futures
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, quote
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import uuid
import requests

import library as lib
from library import PROJECT, PYTHON, STUDIO, read, write, draft, update, import_picture, add_voice, inside, lock, draft_file

class MediaPage(HTMLParser):
    def __init__(self, url):
        super().__init__(convert_charrefs=True)
        self.url=url
        self.images=set()
        self.links=set()
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="a" and a.get("href"):
            self.links.add(urljoin(self.url,a["href"]))
        if tag not in ("a","img","source","meta"): return
        if tag=="meta" and a.get("property")!="og:image": return
        urls=[a.get(k,"") for k in ("href","data-src","src","content")]
        urls.extend(x.strip().split(" ")[0] for x in a.get("srcset","").split(","))
        for raw in urls:
            u=urljoin(self.url,raw)
            if raw and re.search(r"\.(jpg|webp|jpeg|png)(\?|$)",u,re.I) and not re.search(r"/(icon|logo|head|footer|share|nav|common)/",u,re.I):
                self.images.add(u)

def public_get(url, **kw):
    if urlsplit(url).scheme not in ("https","http"): raise ValueError("需要公开网页链接")
    r=requests.get(url,timeout=(12,45),**kw)
    r.raise_for_status()
    return r

def discover(role, query=""):
    d=draft(role)
    # Retain all established official pages for this franchise. New roles can supply new sources.
    pages=list(d.get("sources",[]))
    if role in ("illya","kuro","miyu"):
        for row in read(lib.INDEX):
            for o in row["origins"]:
                u=o.get("page","")
                if u.startswith("https://") and u not in pages:pages.append(u)
    key=os.environ.get("BRAVE_SEARCH_API_KEY")
    if key:
        result=public_get("https://api.search.brave.com/res/v1/web/search",params={"q":query or " ".join([d["name"],d["work"],"公式 キャラクター フィギュア ビジュアル"]),"count":15},headers={"X-Subscription-Token":key}).json()
        pages.extend(i["url"] for i in result.get("web",{}).get("results",[]))
    pages=list(dict.fromkeys(pages))
    update(role,sources=pages)
    return dict(pages=pages,webSearch=bool(key),message="可导入官方页面，或由 MCP 客户端搜索后传入来源链接。")

def collect(role, urls):
    d=draft(role)
    queue=list(dict.fromkeys(urls or d.get("sources",[])))
    if not queue: raise ValueError("请先发现来源或输入官网网址")
    visited=set()
    journal=draft_file(role).with_suffix(".采集.json")
    log=read(journal) if journal.exists() else {}
    errors={}
    def fetch(u,page):
        hit=log.get(u,{})
        if hit.get("file") and inside(lib.ROOT,hit["file"]).is_file():return hit
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/(Path(urlsplit(u).path).name or "image")
            with public_get(u,stream=True) as resp,f.open("wb") as dest:
                for chunk in resp.iter_content(131072):dest.write(chunk)
            file=import_picture(f,[], "网络图片",page,d["work"] or d["name"],u)
            return dict(page=page,file=file)
    while queue:
        page=queue.pop(0)
        if page in visited:continue
        visited.add(page)
        try:
            if re.search(r"\.(jpg|jpeg|png|webp)(\?|$)",page,re.I):images=[page]
            else:
                r=public_get(page);parser=MediaPage(r.url);parser.feed(r.content.decode("utf8","replace"))
                images=parser.images
                if urlsplit(page).hostname=="kdcolle.kadokawa.co.jp" and "/product/illya/" in page:
                    queue.extend(u for u in parser.links if re.fullmatch(r"https://kdcolle\.kadokawa\.co\.jp/product/illya/(?:\d+\.html|page-\d+/)",u) and u not in visited)
                    images=[u for u in images if "/media/" in u]
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                jobs={pool.submit(fetch,u,page):u for u in images}
                for job in concurrent.futures.as_completed(jobs):
                    u=jobs[job]
                    try:log[u]=job.result()
                    except Exception as e:errors[u]=str(e);log[u]=dict(page=page,error=str(e))
            write(journal,log)
        except Exception as e:errors[page]=str(e)
    summary=dict(pages=len(visited),saved=sum("file" in r for r in log.values()),failed=errors)
    update(role,sources=list(dict.fromkeys(d.get("sources",[])+list(visited))),lastCollection=summary)
    return summary

def collect_audio(role, servant):
    """Collect unreviewed game recordings separately from published speaker lines."""
    servant=int(servant)
    jp=public_get(f"https://api.atlasacademy.io/nice/JP/servant/{servant}?lore=true").json()
    cn=public_get(f"https://api.atlasacademy.io/nice/CN/servant/{servant}?lore=true").json()
    def entries(data):
        for group in data["profile"]["voices"]:
            for line in group["voiceLines"]:
                yield from zip(line["id"],line["audioAssets"],line["text"])
    translations={k:re.sub(r"\[r\]|\r|\n","",t) for k,_,t in entries(cn)}
    folder=lib.ROOT/"待核对原声"/role/str(servant);folder.mkdir(parents=True,exist_ok=True)
    index=folder/"index.json"
    rows=read(index) if index.exists() else {}
    for key,url,japanese in entries(jp):
        # The source sometimes includes supporting cast. Keep source ID and review before publishing.
        if not re.fullmatch(r"[A-Za-z0-9_-]+",key):continue
        dest=folder/(key+".mp3")
        if dest.is_file() and key in rows and "error" not in rows[key]:continue
        try:
            data=public_get(url).content
            tmp=dest.with_suffix(".part");tmp.write_bytes(data)
            subprocess.run(["ffprobe","-v","error",str(tmp)],check=True)
            os.replace(tmp,dest)
            rows[key]=dict(file=str(dest.relative_to(lib.ROOT)),text=translations.get(key,""),japanese=japanese,url=url)
        except Exception as e:rows[key]=dict(error=str(e),url=url)
        write(index,rows)
    return dict(index=str(index),count=len(rows),failed=sum("error" in r for r in rows.values()))

def gsv_profile(role):
    name={"illya":"伊莉雅","kuro":"小黑","miyu":"美游"}.get(role)
    if lib.BASE.name!="魔伊" or not name:return None
    path=lib.BASE/"试听记录"/("GPT-SoVITS-"+name)/"评分.json"
    return read(path) if path.is_file() else None

def preferred_gsv(role):
    profile=gsv_profile(role)
    if not profile:return None
    key=profile["reference"]
    bank="伊莉雅原声库" if role=="illya" else "双人训练原声库"
    return lib.ROOT/"日语原声"/bank/(key[:3]+"-0_"+key[3:]+".mp3")

def synth(role, reference, japanese, subtitle, scene="tap", ref_text="", backend="qwen-local", emotion_override="", tone_note=""):
    if not japanese.strip() or not subtitle.strip():raise ValueError("请填写日语台词与中文字幕")
    from emotion import PROFILES, plan, finish
    style=""
    ref=Path(reference).resolve()
    if not ref.is_file():raise FileNotFoundError(ref)
    selected=lib.ROOT/"日语原声/已选声线/声线.json"
    if selected.is_file():
        entry=read(selected).get(role)
        if entry and ref==(selected.parent/entry["sample"]).resolve():
            ref_text=ref_text or entry["sample_text"]
            style=entry.get("style","")
    sentences=plan(japanese,scene,subtitle,style)
    if emotion_override and emotion_override in PROFILES:
        sentences=[(part, emotion_override) for part, _ in sentences]
    with tempfile.TemporaryDirectory() as td:
        out=Path(td)/"line.wav"
        if backend in ("gsv-local","gsv-local-04"):
            source=preferred_gsv(role)
            if not source or ref!=source.resolve():
                raise ValueError("请载入已评分角色的固定原声。自选录音可改用 qwen-local。")
            profile=gsv_profile(role)
            take=profile["preferred"]
            py=PROJECT/"工作台/GPT-SoVITS/.venv/Scripts/python.exe"
            result=subprocess.run([str(py),str(STUDIO/"gsv_illya.py"),"--role",role,"--speak",japanese.replace("美遊","みゆ"),str(out)],
                                  capture_output=True,encoding="utf8",errors="replace",env=dict(os.environ,PYTHONIOENCODING="utf-8",GSV_CPU_INFER="1" if profile.get("device")=="cpu" else "0"))
            if result.returncode:raise RuntimeError(result.stderr[-900:])
            return add_voice(role,out,subtitle,scene,japanese,"AI合成 · GPT-SoVITS v2 · "+take,
                             source.relative_to(lib.ROOT).as_posix(),[label for _,label in sentences],role+"-v2/"+take,tone_note=tone_note)
        if backend=="qwen-local":
            py=PYTHON
            subprocess.run([str(py),str(STUDIO/"qwen_voice.py"),str(ref),japanese,str(out),scene,subtitle,ref_text,style],check=True,
                           stdout=None if os.name!="nt" else subprocess.DEVNULL)
        elif backend=="gpt-sovits":
            body=dict(text=japanese,text_lang="ja",ref_audio_path=str(ref),prompt_text=ref_text,prompt_lang="ja",media_type="wav",streaming_mode=False)
            url=os.environ.get("GPT_SOVITS_URL","http://127.0.0.1:9880").rstrip("/")
            segments=[]
            for i,(sentence,label) in enumerate(sentences):
                body.update(text=sentence,temperature=PROFILES[label][0])
                response=requests.post(url+"/tts",json=body,timeout=(10,240))
                response.raise_for_status()
                part=Path(td)/f"part-{i}.wav"
                part.write_bytes(response.content)
                segments.append((part,label))
            finish(segments,out,.92)
        else:raise ValueError("未知语音引擎")
        return add_voice(role,out,subtitle,scene,japanese,"AI合成 · "+backend,str(ref),
                         emotions=[label for _,label in sentences],tone_note=tone_note)

def local_inference(mode, value, output, *args):
    python = PYTHON if mode == "recognize" else PROJECT / ".engine/Scripts/python.exe"
    process = subprocess.run([str(python), str(STUDIO / "local_models.py"), mode, value,
                              str(output), *args], capture_output=True, encoding="utf8",
                             errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if process.returncode:
        raise RuntimeError(process.stderr[-900:] or "本地推理失败")


def recognize(path):
    if not Path(path).is_file():
        raise ValueError("请先选择音频文件")
    with tempfile.TemporaryDirectory() as work:
        output = Path(work) / "text.txt"
        local_inference("recognize", path, output)
        return output.read_text("utf8")


def local_picture(role, prompt, image=""):
    source = [str(inside(lib.ROOT, image))] if image else []
    with tempfile.TemporaryDirectory() as work:
        output = Path(work) / "portrait.png"
        local_inference("draw", prompt, output, *source)
        return import_picture(output, [draft(role)["name"]], "本地生图", title=prompt, original=image)


def _visual_tags_from_persona(persona):
    """从中文人设描述中提取常见发色、发型与服饰英文提示词，锁定角色外观特征。"""
    p = persona or ""
    mapping = [
        ("银发", "silver white hair"), ("白发", "white hair"), ("黑长直", "long black hair"),
        ("黑发", "black hair"), ("粉发", "pink hair"), ("蓝发", "blue hair"),
        ("金发", "blonde hair"), ("红发", "red hair"), ("茶发", "brown hair"), ("褐发", "brown hair"),
        ("苍绿", "turquoise hair"), ("双马尾", "twintails"), ("短发", "short hair"),
        ("女仆", "maid outfit"), ("连衣裙", "white dress"), ("魔法少女", "magical girl outfit"),
        ("紫瞳", "purple eyes"), ("红瞳", "red eyes"), ("异色瞳", "heterochromia"),
    ]
    tags = [en for zh, en in mapping if zh in p]
    return ", ".join(tags)


def stylize_chibi(role, image, name="", extra_prompt=""):
    """用选中的立绘生成魔伊同款 Q 版立绘（自动加载本地 Q 版 LoRA），并提取为透明桌宠形象。"""
    import online
    src = inside(lib.ROOT, image)
    if not src.is_file():
        raise FileNotFoundError(src)
    # 同步 .env 中的 LoRA 配置到推理子进程环境
    env_extra = {}
    for k in ("PET_CHIBI_LORA", "PET_CHIBI_LORA_SCALE", "PET_CHIBI_TRIGGER"):
        v = online.env_value(k, "")
        if v:
            env_extra[k] = v
    d = draft(role)
    vis = _visual_tags_from_persona(d.get("persona", ""))
    base_desc = f"cute anime girl, {vis}, preserve original colors and outfit" if vis else "cute anime girl, preserve original hair color, eye color and outfit"
    prompt = extra_prompt.strip() or base_desc
    with tempfile.TemporaryDirectory() as work:
        output = Path(work) / "chibi.png"
        python = PROJECT / ".engine/Scripts/python.exe"
        proc = subprocess.run(
            [str(python), str(STUDIO / "local_models.py"), "chibi", prompt, str(output), str(src)],
            capture_output=True, encoding="utf8", errors="replace",
            env=dict(os.environ, PYTHONIOENCODING="utf-8", **env_extra),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode:
            raise RuntimeError(proc.stderr[-900:] or "Q 版立绘生成失败")
        raw_rel = import_picture(output, [name or draft(role)["name"]], "Q版立绘", title="Q版风格化", original=image)
    transparent_rel = lib.extract_portrait(role, raw_rel)
    update(role, image=transparent_rel, model="", chibiReady=True)
    return transparent_rel


def translate(text):
    if not os.environ.get("PET_LLM_URL"):
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "text.txt"
            local_inference("translate", text, output)
            return output.read_text("utf8")
    url=os.environ.get("PET_LLM_URL","http://localhost:11434/v1").rstrip("/")
    headers={}
    if os.environ.get("PET_LLM_KEY"):headers["Authorization"]="Bearer "+os.environ["PET_LLM_KEY"]
    model=os.environ.get("PET_LLM_MODEL")
    if not model:
        models=requests.get(url+"/models",headers=headers,timeout=8).json()["data"]
        if not models:raise ValueError("本地大模型服务没有可用模型")
        model=models[0]["id"]
    r=requests.post(url+"/chat/completions",headers=headers,json=dict(model=model,messages=[dict(role="system",content="将输入台词翻译成自然的日语。只输出日语译文。"),dict(role="user",content=text)]),timeout=90)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

def chibi(role,image,workflow,prompt):
    """ComfyUI API-format image-to-image workflow. Never launch user-supplied commands."""
    graph=read(Path(workflow))
    inputs=[n for n in graph.values() if n.get("class_type")=="LoadImage"]
    if not inputs or not any(n.get("class_type")=="SaveImage" for n in graph.values()):
        raise ValueError("工作流需要 LoadImage 输入和 SaveImage 输出，请从 ComfyUI 导出 API 格式")
    if len(inputs)>1:raise ValueError("请选择单参考图工作流")
    endpoint=os.environ.get("COMFYUI_URL","http://127.0.0.1:8188").rstrip("/")
    with inside(lib.ROOT,image).open("rb") as f:
        res=requests.post(endpoint+"/upload/image",files={"image":(uuid.uuid4().hex+".png",f)},timeout=45)
    res.raise_for_status(); inputs[0]["inputs"]["image"]=res.json()["name"]
    for n in graph.values():
        for k,v in n.get("inputs",{}).items():
            if isinstance(v,str):n["inputs"][k]=v.replace("{prompt}",prompt)
    r=requests.post(endpoint+"/prompt",json={"prompt":graph},timeout=30);r.raise_for_status()
    job=r.json()["prompt_id"]
    update(role,generation=dict(job=job,image=image,prompt=prompt,workflow=str(workflow),endpoint=endpoint))
    return finish_chibi(role)

def finish_chibi(role):
    task=draft(role)["generation"];job=task["job"];endpoint=task["endpoint"]
    for _ in range(480):
        r=requests.get(endpoint+"/history/"+job,timeout=20);r.raise_for_status()
        item=r.json().get(job)
        if item:break
        time.sleep(1)
    else:raise TimeoutError("生成仍在排队，稍后可继续取回结果")
    if item.get("status",{}).get("status_str")=="error":raise ValueError("ComfyUI 工作流运行失败，请查看服务日志")
    saved=[]
    for output in item["outputs"].values():
        for im in output.get("images",[]):
            data=requests.get(endpoint+"/view",params=im,timeout=45);data.raise_for_status()
            with tempfile.TemporaryDirectory() as td:
                path=Path(td)/Path(im["filename"]).name;path.write_bytes(data.content)
                saved.append(import_picture(path,[draft(role)["name"]],"Q版候选","",task["prompt"],task["image"]))
    if not saved:raise ValueError("工作流没有返回图片")
    update(role,history=draft(role)["history"]+[dict(task,results=saved)])
    return saved


def vip_search_images(role, name, requirement, count=10, tier="free"):
    """按需求描述搜索并下载图片，用户免费版禁止联网下载，开发者版无限制。"""
    import online
    if not lib.is_dev_mode() and (tier != "paid" or not online.status().get("enabled")):
        raise ValueError("按需求联网搜图下载为 VIP 功能，请先升级配置或直接上传本地图片。")
    limit = max(1, min(99, int(count)))
    req = (requirement or "").strip()
    if not req:
        raise ValueError("请填写图片需求描述")
    if online.status().get("enabled"):
        prompt = (
            f"用户要为角色「{name}」搜索桌宠立绘图片，需求描述：「{req}」，目标数量：{limit} 张。\n"
            "请给出 1 条最精准的搜索关键词（日文或英文均可），只输出搜索词本身，不要解释。"
        )
        query = online.request_text(prompt, task="dialogue").strip().splitlines()[0][:120]
    else:
        query = f"{name} {req}".strip()
    found = discover(role, query=query)
    pages = found.get("pages") or []
    if not pages:
        return dict(query=query, limit=limit, saved=0, message="未找到可采集网页，可先配置搜索密钥或直接上传本地图片。")
    summary = collect(role, pages[:limit])
    return dict(query=query, limit=limit, **summary)


def vip_search_audio(role, name, requirement, tier="free"):
    """按需求描述搜索音源来源，用户免费版禁止联网下载，开发者版无限制。"""
    import online
    if not lib.is_dev_mode() and (tier != "paid" or not online.status().get("enabled")):
        raise ValueError("按需求联网搜索下载音源为 VIP 功能，请先升级配置或直接上传本地音频。")
    req = (requirement or "").strip()
    if not req:
        raise ValueError("请填写音源需求描述")
    if online.status().get("enabled"):
        prompt = (
            f"用户要为桌宠角色「{name}」寻找语音参考音源，需求：「{req}」。\n"
            "请给出适合检索的关键词与简短建议（60字以内）。"
        )
        advice = online.request_text(prompt, task="dialogue").strip()
    else:
        advice = f"已按关键词检索：{name} {req}"
    found = discover(role, query=f"{name} {req} voice audio")
    return dict(advice=advice, pages=found.get("pages", [])[:10])


