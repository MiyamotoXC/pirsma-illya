"""Character drafts, flat image library and immutable, offline pet packages."""
import contextlib
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import uuid
import wave
import msvcrt

STUDIO = Path(__file__).resolve().parent
WORKBENCH = STUDIO.parent
PROJECT = WORKBENCH.parent
PRODUCTS = PROJECT / "产品"
MODELS = WORKBENCH / "模型"
TEMPLATES = WORKBENCH / "通用模板"
BASIC_MOTIONS_FILE = TEMPLATES / "basic_motions.json"
THEMES_FILE = TEMPLATES / "themes.json"
PYTHON = PROJECT / ".runtime/Scripts/python.exe"


def product_path(name):
    if not re.fullmatch(r"[\w -]{1,48}", name) or name != name.strip() or Path(name).is_reserved():
        raise ValueError("产品名称请使用中文、字母、数字、空格或短横线")
    path = (PRODUCTS / name).resolve()
    if path.parent != PRODUCTS.resolve():
        raise ValueError("产品路径无效")
    return path


def switch_product(name):
    global BASE, ROOT, INDEX, PACKS, DRAFTS, ART, VOICE
    path = product_path(name)
    if not path.is_dir():
        raise FileNotFoundError("产品不存在：" + name)
    os.environ["PET_PRODUCT"] = name
    BASE = path
    ROOT = BASE / "素材库"
    INDEX = ROOT / "图片索引.json"
    PACKS = BASE / "角色包"
    DRAFTS = BASE / "制作草稿"
    ART = ROOT / "组合画面/阵容.json"
    VOICE = ROOT / "日语原声/catalog.json"
    return str(BASE)


BASE = product_path(os.environ.get("PET_PRODUCT", "魔伊"))
ROOT = BASE / "素材库"
INDEX = ROOT / "图片索引.json"
PACKS = BASE / "角色包"
DRAFTS = BASE / "制作草稿"
ART = ROOT / "组合画面/阵容.json"
VOICE = ROOT / "日语原声/catalog.json"
SCENES = "morning noon evening goodnight startup tap focus_start focus_end break birthday custom".split()


def read(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


THEMES = read(THEMES_FILE) if THEMES_FILE.is_file() else [
    dict(id="starlight", label="星光樱粉", accent="#C83A77", accent2="#9752B2", grad1="#FFE5EF", grad2="#F6ECFA", grad3="#E9E5FF", bubbleBg="#FFF8FB", bubbleBorder="#DEABC2", text="#5E354E", bubbleRadius=14, bubbleBorderWidth=1.2, bubbleOpacity=0.96, bubbleFontSize=13, bubbleShadow=True),
]

BASIC_MOTION_IDS_DEFAULT = {
    m["id"] for m in (read(BASIC_MOTIONS_FILE) if BASIC_MOTIONS_FILE.is_file() else [])
} or {
    "walk", "wave", "sit", "sideLay",
    "hop", "bow", "nod", "shake", "stretch", "sleep", "cheer",
    "clap", "tiltHead", "shy", "typing", "yawn", "spin",
}


def get_theme():
    """读取当前作品独立主题与聊天气泡配置，默认星光樱粉。"""
    path = BASE / "场景/theme.json"
    base = dict(THEMES[0])
    if path.is_file():
        data = read(path)
        if isinstance(data, dict) and data.get("id"):
            base.update(data)
    return base


def save_theme(theme_id):
    """保存预设主题风格到 场景/theme.json。"""
    matched = next((t for t in THEMES if t["id"] == theme_id), None)
    if matched is None:
        raise ValueError("未知的主题风格：" + str(theme_id))
    write(BASE / "场景/theme.json", matched)
    return matched


def save_custom_theme(theme_data):
    """校验并保存自定义主题与聊天气泡配置到 场景/theme.json。"""
    import theme_designer
    merged = get_theme()
    merged.update(theme_data or {})
    clean = theme_designer.sanitize_theme(merged, fallback_label=str(merged.get("label") or "自定义主题"))
    write(BASE / "场景/theme.json", clean)
    return clean


def set_product_icon(image_path):
    """将指定图片转换为多分辨率 桌宠.ico 并重新编译当前作品的 桌宠.exe 嵌入图标。"""
    from PIL import Image, ImageOps
    src = Path(image_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(src)
    ico_path = BASE / "桌宠.ico"
    if src.suffix.lower() == ".ico":
        shutil.copyfile(src, ico_path)
    else:
        with Image.open(src) as raw:
            im = raw.convert("RGBA")
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
        w, h = im.size
        # 人物全身竖图自动取上方头像区域裁切为正方形，避免图标中人物过小
        if h > w * 1.2:
            side = min(w, int(h * 0.55))
            left = (w - side) // 2
            im = im.crop((left, 0, left + side, side))
        else:
            im = ImageOps.pad(im, (max(w, h), max(w, h)), color=(0, 0, 0, 0))
        im = im.resize((256, 256), Image.Resampling.LANCZOS)
        im.save(ico_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])

    # 重新编译当前作品的 桌宠.exe 以嵌入新图标
    exe_path = (BASE / "桌宠.exe").resolve()
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(WORKBENCH / "运行端/build.ps1"), "-Output", str(exe_path)],
        capture_output=True, text=True, encoding="utf8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip()[-400:] or "重新编译桌宠图标失败（请先关闭正在运行的该桌宠）")
    return dict(icon=str(ico_path), exe=str(exe_path))


def create_product(name):
    path = product_path(name)
    with tempfile.TemporaryDirectory(dir=PRODUCTS) as work:
        stage = Path(work) / name
        assets = stage / "素材库"
        (assets / "图片").mkdir(parents=True)
        write(assets / "图片索引.json", [])
        write(assets / "组合画面/阵容.json", {})
        write(assets / "日语原声/catalog.json", {"characters":[]})
        write(assets / "日语原声/team.json", {})
        write(assets / "日语原声/开场与告别/lines.json", {})
        write(stage / "角色包/active.json", {})
        (stage / "制作草稿").mkdir()
        (stage / "场景").mkdir()
        # 子产物仅保存专属自定义动作增量，通用基础动作运行时直接调用 工作台/通用模板/basic_motions.json
        write(stage / "场景/motions.json", [])
        shutil.copyfile(WORKBENCH / "运行端/桌宠.exe", stage / "桌宠.exe")
        if path.exists():
            raise ValueError("产品名称已存在")
        stage.rename(path)
    return path


@contextlib.contextmanager
def lock():
    DRAFTS.mkdir(exist_ok=True)
    with (DRAFTS / ".lock").open("a+b") as f:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def role_id(value):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", value):
        raise ValueError("角色 ID 使用小写英文字母、数字、短横线或下划线")
    return value


def draft_file(role):
    return DRAFTS / (role_id(role) + ".json")


def draft(role):
    path = draft_file(role)
    if path.exists():
        return read(path)
    c = next((c for c in read(VOICE)["characters"] if c["id"] == role), None)
    return dict(id=role, name=c["name"] if c else role, aliases=[], work="", image=read(ART).get(role, {}).get("file",""),
                lines=c["lines"] if c else [], model="", sources=[], history=[])


def update(role, **fields):
    with lock():
        d = draft(role)
        d.update(fields)
        write(draft_file(role), d)
        return d


def inside(base, relative):
    p = (base / relative).resolve()
    if not p.is_relative_to(base.resolve()):
        raise ValueError("文件路径超出素材目录")
    return p


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def import_picture(path, characters, kind="用户上传", page="", title="", original=""):
    path = Path(path)
    # Probe the file contents; extension alone does not establish an image.
    cmd = ["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=codec_name","-of","csv=p=0",str(path)]
    codec = subprocess.check_output(cmd, encoding="utf8").strip()
    ext = {"mjpeg":".jpg","png":".png","webp":".webp","bmp":".bmp","gif":".gif"}.get(codec)
    if not ext:
        raise ValueError("不支持的图片格式 " + codec)
    digest = sha(path)
    with lock():
        rows = read(INDEX)
        record = next((r for r in rows if r["sha256"] == digest), None)
        if record is None:
            stem = re.sub(r'[^\w.+-]', '-', '-'.join(characters+[kind,path.stem]))[:72]
            dest = ROOT / "图片" / (stem + "-" + digest[:12] + ext)
            shutil.copyfile(path,dest)
            record = dict(file=dest.relative_to(ROOT).as_posix(), sha256=digest, types=[],characters=[],origins=[])
            rows.append(record)
        origin = dict(page=page,title=title or path.stem,original=original or path.name)
        if origin not in record["origins"]:
            record["origins"].append(origin)
        record["types"] = sorted(set(record["types"]+[kind]))
        record["characters"] = sorted(set(record["characters"]+characters))
        write(INDEX,rows)
        return record["file"]


def add_voice(role, path, subtitle, scene="tap", japanese="", origin="用户上传", reference="", emotions=None, gsv_profile=None, tone_note="", rating=0, review_note=""):
    if scene not in SCENES or not subtitle.strip():
        raise ValueError("请选择触发场景，并填写中文字幕")
    d = draft(role)
    folder = ROOT/"日语原声"/role_id(role)
    folder.mkdir(exist_ok=True)
    from voice_quality import sibling, inspect, VERSION
    with sibling(folder/"voice.wav") as out:
        subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-i",str(path),"-vn","-ac","1","-ar","44100","-c:a","pcm_s16le",str(out)],check=True)
        with wave.open(str(out)) as wav:
            seconds = wav.getnframes()/wav.getframerate()
        if seconds <= 0:
            raise ValueError("录音为空")
        key = sha(out)[:20]
        dest = folder/(key+".wav")
        with lock():
            os.replace(out,dest)
            d=draft(role)
            ident=role+"."+key
            line=dict(id=ident,events=[scene],text=subtitle,japanese=japanese,seconds=seconds,audio=dest.relative_to(ROOT).as_posix(),origin=origin,reference=reference)
            if emotions:
                line["emotions"]=emotions
            if gsv_profile:
                line["gsvProfile"]=gsv_profile
            if tone_note:
                line["toneNote"]=tone_note.strip()
            if rating:
                line["rating"]=max(1,min(5,int(rating)))
            if review_note:
                line["reviewNote"]=review_note.strip()
            if origin.startswith("AI合成"):
                inspect(dest)
                line["cleanup"]=VERSION
            d["lines"]=[l for l in d["lines"] if l["id"]!=ident]+[line]
            write(draft_file(role),d)
        return line


def rate_voice(role, line_id, rating, review_note="", tone_note=None, emotion=None):
    """Save user experience rating (1-5), review note, and optional tone/emotion feedback."""
    score = max(1, min(5, int(rating)))
    with lock():
        d = draft(role)
        target = next((l for l in d["lines"] if l.get("id") == line_id), None)
        if target is None:
            raise ValueError("未找到指定台词：" + str(line_id))
        target["rating"] = score
        if review_note is not None:
            target["reviewNote"] = str(review_note).strip()
        if tone_note is not None:
            target["toneNote"] = str(tone_note).strip()
        if emotion is not None:
            emo = str(emotion).strip()
            if emo and emo != "自动判断":
                target["emotions"] = [emo]
        write(draft_file(role), d)
        reviews_path = DRAFTS / (role_id(role) + ".reviews.json")
        reviews = read(reviews_path) if reviews_path.is_file() else {}
        reviews[line_id] = dict(
            rating=score,
            reviewNote=target.get("reviewNote", ""),
            toneNote=target.get("toneNote", ""),
            emotions=target.get("emotions", []),
            text=target.get("text", ""),
        )
        write(reviews_path, reviews)
        return target


def art_history_file(role):
    return DRAFTS / (role_id(role) + ".art_history.json")


def record_art_history(role, rel_file, mode="raw", note=""):
    """记录一次形象生成或保存快照，便于随时撤销还原与查看历史版本。"""
    import time
    rel = str(rel_file or "").replace("\\", "/").strip()
    if not rel:
        return []
    full = inside(ROOT, rel)
    if not full.is_file():
        return []
    with lock():
        path = art_history_file(role)
        rows = read(path) if path.is_file() else []
        if rows and rows[0].get("file") == rel and rows[0].get("mode") == mode:
            return rows
        entry = dict(
            id=uuid.uuid4().hex[:10],
            file=rel,
            mode=mode or "raw",
            note=(note or "").strip()[:48],
            time=time.strftime("%m-%d %H:%M:%S"),
        )
        rows = [entry] + rows
        rows = rows[:40]
        write(path, rows)
        return rows


def list_art_history(role):
    """返回本角色有效存在的历史形象版本列表（按最新在前排序）。"""
    path = art_history_file(role)
    rows = read(path) if path.is_file() else []
    valid = []
    for row in rows:
        rel = str(row.get("file", "")).replace("\\", "/")
        try:
            full = inside(ROOT, rel)
        except Exception:
            continue
        if full.is_file():
            valid.append(dict(row, path=str(full), name=full.name))
    return valid


def delete_art_history(role, entry_id):
    """从历史版本记录中移除指定条目（不强制删图，保留素材库控制权）。"""
    with lock():
        path = art_history_file(role)
        if not path.is_file():
            return []
        rows = [r for r in read(path) if r.get("id") != entry_id]
        write(path, rows)
        return list_art_history(role)


def delete_pictures(files):
    """批量从本作品素材库删除指定图片，并同步清理草稿中失效的引用。"""
    targets = {str(f).replace("\\", "/").strip() for f in (files or []) if str(f).strip()}
    if not targets:
        return dict(removed=0)
    removed = 0
    with lock():
        rows = read(INDEX) if INDEX.is_file() else []
        kept = []
        for row in rows:
            rel = str(row.get("file", "")).replace("\\", "/")
            if rel in targets:
                removed += 1
                try:
                    p = inside(ROOT, rel)
                    if p.is_file():
                        p.unlink()
                except Exception:
                    pass
            else:
                kept.append(row)
        write(INDEX, kept)
        # 清理本作品草稿中指向已删图片的字段
        if DRAFTS.is_dir():
            for dp in DRAFTS.glob("*.json"):
                if dp.name.endswith((".plan.json", ".workflow.json", ".reviews.json", ".采集.json")):
                    continue
                d = read(dp)
                if isinstance(d, dict) and str(d.get("image", "")).replace("\\", "/") in targets:
                    d["image"] = ""
                    d["model"] = ""
                    d["chibiReady"] = False
                    write(dp, d)
    return dict(removed=removed)


def delete_voices(role, line_ids):
    """批量删除指定角色的台词记录，并安全移除不再被引用的音频文件。"""
    targets = {str(i).strip() for i in (line_ids or []) if str(i).strip()}
    if not targets:
        return dict(removed=0)
    removed = 0
    with lock():
        d = draft(role)
        kept = []
        removed_audios = []
        for line in d.get("lines", []):
            if line.get("id") in targets:
                removed += 1
                if line.get("audio"):
                    removed_audios.append(str(line["audio"]))
            else:
                kept.append(line)
        d["lines"] = kept
        write(draft_file(role), d)

        # 仅删除本作品剩余台词中不再引用的音频文件
        still_used = {str(l.get("audio", "")) for l in kept if l.get("audio")}
        if DRAFTS.is_dir():
            for dp in DRAFTS.glob("*.json"):
                if dp == draft_file(role) or dp.name.endswith((".plan.json", ".workflow.json", ".reviews.json", ".采集.json")):
                    continue
                other = read(dp)
                if isinstance(other, dict):
                    for ol in other.get("lines", []):
                        if ol.get("audio"):
                            still_used.add(str(ol["audio"]))
        for rel in set(removed_audios):
            if rel not in still_used:
                try:
                    p = inside(ROOT, rel)
                    if p.is_file():
                        p.unlink()
                except Exception:
                    pass

        reviews_path = DRAFTS / (role_id(role) + ".reviews.json")
        if reviews_path.is_file():
            reviews = read(reviews_path)
            changed = False
            for tid in targets:
                if tid in reviews:
                    reviews.pop(tid, None)
                    changed = True
            if changed:
                write(reviews_path, reviews)
    return dict(removed=removed)


def update_voice_line(role, line_id, text=None, japanese=None, scene=None, emotion=None, tone_note=None):
    """Edit subtitle, Japanese text, trigger scene, emotion, and tone note of an existing voice line."""
    with lock():
        d = draft(role)
        target = next((l for l in d["lines"] if l.get("id") == line_id), None)
        if target is None:
            raise ValueError("未找到指定台词：" + str(line_id))
        if text is not None and str(text).strip():
            target["text"] = str(text).strip()
        if japanese is not None:
            target["japanese"] = str(japanese).strip()
        if scene is not None and scene in SCENES:
            target["events"] = [scene]
        if emotion is not None:
            emo = str(emotion).strip()
            if emo and emo != "自动判断":
                target["emotions"] = [emo]
        if tone_note is not None:
            target["toneNote"] = str(tone_note).strip()
        write(draft_file(role), d)
        return target


def extract_portrait(role, image, box=None, outline=None):
    if box and outline:
        raise ValueError("请选择框选或轮廓中的一种")
    source = inside(ROOT, image)
    engine = PYTHON
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / (draft(role)["name"] + "-透明立绘.png")
        result = subprocess.run(
            [str(engine), str(STUDIO / "cutout.py"), str(source), str(output),
             *[str(value) for value in (box or [])], *(["--outline",json.dumps(outline)] if outline else [])],
            capture_output=True, text=True, encoding="utf8", errors="replace",
            env=dict(os.environ, PYTHONIOENCODING="utf8"), timeout=60
        )
        if result.returncode:
            raise ValueError(result.stderr.strip().splitlines()[-1] if result.stderr else "提取角色形象失败")
        return import_picture(output, [draft(role)["name"]], "提取立绘", title="从选区提取的透明立绘", original=image)


def model_files(model):
    model=Path(model).resolve()
    refs=read(model)["FileReferences"]
    required=[refs["Moc"],*refs["Textures"]]
    required += [refs[k] for k in ("Physics","Pose","DisplayInfo","UserData") if refs.get(k)]
    required += [e["File"] for e in refs.get("Expressions",[])]
    for motions in refs.get("Motions",{}).values():
        for m in motions:
            required.append(m["File"])
            if m.get("Sound"): required.append(m["Sound"])
    for rel in required:
        file=inside(model.parent,rel)
        if not file.is_file(): raise FileNotFoundError(file)
    if inside(model.parent,refs["Moc"]).read_bytes()[:4]!=b"MOC3":
        raise ValueError("需要 Cubism 导出的有效 moc3 模型")
    return [model]+[inside(model.parent,r) for r in set(required)]


def attach_motion(role, action, filename):
    """Create a new model draft with a Cubism clip mapped to a shared action."""
    actions = read(STUDIO / "motions.json")
    if action not in {item["id"] for item in actions}:
        raise ValueError("未知的动作模组")
    source = Path(filename).resolve()
    clip = read(source)
    if clip.get("Version") != 3 or not clip.get("Curves") or clip.get("Meta", {}).get("Duration", 0) <= 0:
        raise ValueError("需要有效的 Cubism motion3.json")
    selected = draft(role).get("model")
    if not selected:
        raise ValueError("请先导入 Live2D 模型")
    model = Path(selected).resolve()
    files = model_files(model)
    folder = DRAFTS / (role_id(role) + "-motions-" + uuid.uuid4().hex[:8])
    folder.mkdir(parents=True)
    for file in files:
        target = folder / file.relative_to(model.parent)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)
    path = folder / model.name
    manifest = read(path)
    group = manifest["FileReferences"].setdefault("Motions", {})
    relative = "motions/" + action + "-" + sha(source)[:12] + ".motion3.json"
    target = folder / relative
    target.parent.mkdir(exist_ok=True)
    shutil.copyfile(source, target)
    group[action] = [{"File": relative}]
    write(path, manifest)
    return update(role, model=str(path.resolve()))


def is_dev_mode():
    """本机开发者模式拥有无限权限。"""
    return os.environ.get("PET_DEV_MODE") == "1"


def is_team_enabled(name=None):
    """多角色组队在用户版中为魔伊专用，开发者版无限制。"""
    return is_dev_mode() or (name or BASE.name) == "魔伊"


def assert_single_role_allowed(role):
    """Reject adding a second character to non-魔伊 products."""
    if is_team_enabled():
        return
    index = PACKS / "active.json"
    active = read(index) if index.is_file() else {}
    others = [k for k in active if k != role]
    if others:
        raise ValueError(
            f"当前产品「{BASE.name}」已有角色「{others[0]}」。多角色组队目前为「魔伊」专用，自定义产品暂仅支持单角色模式；如需制作新角色，请新建独立产品。"
        )


def publish(role):
    assert_single_role_allowed(role)
    d=draft(role)
    image=inside(ROOT,d["image"])
    if not image.is_file() or not d["lines"]: raise ValueError("发布前请选择立绘，并添加至少一条日语台词")
    if not any(l["events"] for l in d["lines"]): raise ValueError("角色缺少触发事件")
    version=role+"-"+uuid.uuid4().hex[:12]
    folder=PACKS/version
    folder.mkdir(parents=True)
    try:
        dst="portrait"+image.suffix
        shutil.copyfile(image,folder/dst)
        person=dict(id=role,name=d["name"],lines=[])
        (folder/"audio").mkdir()
        for i,l in enumerate(d["lines"]):
            file="audio/%03d.wav"%i
            shutil.copyfile(inside(ROOT,l["audio"]),folder/file)
            person["lines"].append(dict(l,audio=file))
        model=""
        if d["model"]:
            src=Path(d["model"]).resolve()
            for f in model_files(src):
                dest=folder/"model"/f.relative_to(src.parent)
                dest.parent.mkdir(exist_ok=True,parents=True)
                shutil.copyfile(f,dest)
            model="model/"+src.name
        write(folder/"pack.json",dict(schema=1,character=person,portrait=dst,model=model))
        with lock():
            index=PACKS/"active.json"
            active=read(index) if index.exists() else {}
            active[role]=version
            if BASE.name != "魔伊":
                lines=[]
                for item in active.values():
                    character=read(PACKS/item/"pack.json")["character"]
                    lines.append("【"+character["name"]+"】")
                    for line in character["lines"]:
                        lines.extend([line.get("japanese",""),line["text"],""])
                (BASE/"语音台词.txt").write_text("\n".join(lines),"utf-8-sig")
                gallery()
            write(index,active)
        try:
            import desk_rig
            desk_rig.build_desk_module(role)
        except Exception:
            pass
        return version
    except Exception:
        # Only a freshly created unpublished package can reach this branch.
        shutil.rmtree(folder)
        raise


def auto_rig(role, image="", landmarks=None):
    """Automatically estimate face/arm landmarks and build a Live2D moc3 draft."""
    d = draft(role)
    rel = image or d.get("image", "")
    if not rel:
        raise ValueError("请先为角色选择透明立绘")
    source = inside(ROOT, rel)
    if not source.is_file():
        raise FileNotFoundError(source)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if landmarks is None:
        raw = subprocess.check_output(
            [str(PYTHON), str(STUDIO / "auto_landmarks.py"), "portrait", str(source)],
            text=True, encoding="utf8", errors="replace", creationflags=flags, timeout=60,
        )
        marks = json.loads(raw)
        if "error" in marks:
            raise ValueError("自动标定失败：" + marks["error"])
    else:
        marks = landmarks
    folder = DRAFTS / (role_id(role) + "-rig-" + uuid.uuid4().hex[:12])
    folder.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [str(PYTHON), str(STUDIO / "rig.py"), str(source), str(folder), json.dumps(marks, ensure_ascii=False)],
        capture_output=True, text=True, encoding="utf8", errors="replace", creationflags=flags, timeout=120,
    )
    if result.returncode:
        shutil.rmtree(folder, ignore_errors=True)
        raise RuntimeError(result.stderr.strip()[-600:] or "Live2D 绑定生成失败")
    model_path = (folder / "pet.model3.json").resolve()
    model_files(model_path)
    update(role, image=rel, model=str(model_path))
    return dict(model=str(model_path), landmarks=marks)


def verify_product(role="", product=""):
    """Run offline self-test (and optional model-test) against the built desktop pet exe."""
    target = product_path(product) if product else BASE
    exe = target / "桌宠.exe"
    if not exe.is_file():
        raise FileNotFoundError(exe)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    args_list = [["--self-test"]]
    if role:
        args_list.append(["--model-test", role_id(role)])
    checks = []
    ok = True
    for args in args_list:
        proc = subprocess.run(
            [str(exe), *args],
            capture_output=True, text=True, encoding="utf8", errors="replace",
            creationflags=flags, timeout=45,
        )
        passed = proc.returncode == 0
        ok = ok and passed
        checks.append(dict(args=args, passed=passed, exit_code=proc.returncode,
                           output=(proc.stdout + proc.stderr).strip()[-400:]))
    return dict(ok=ok, product=target.name, exe=str(exe), checks=checks)


def gallery():
    rows=read(INDEX)
    outfile=ROOT/"图库.html"
    payload=json.dumps(rows,ensure_ascii=False).replace("<","\\u003c")
    template=(STUDIO/"gallery.html").read_text("utf8")
    outfile.write_text(template.replace("/*DATA*/[]",payload),"utf8")
    return str(outfile)

