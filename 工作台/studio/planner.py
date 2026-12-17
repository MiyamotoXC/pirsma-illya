"""角色模糊检索、关联名称联想与可编辑方案规划。"""
import concurrent.futures
import difflib
import json

import requests

import library as lib
import motion_designer
import online
import pipeline

# 常见动漫与游戏角色别名库（支持昵称、简称与原名互相模糊联想）
KNOWN_ALIASES = [
    ("春日野穹", "缘之空", "穹妹 穹 春日野 sora", "银发双马尾少女，性格怕生傲娇又依赖哥哥，话少但内心细腻温柔。"),
    ("伊莉雅丝菲尔·冯·爱因兹贝伦", "魔法少女伊莉雅", "伊莉雅 illya 魔伊 红宝石", "元气善良的魔法少女，天真活泼、重视伙伴，偶尔会吐槽。"),
    ("克洛伊·冯·爱因兹贝伦", "魔法少女伊莉雅", "小黑 kuro 克洛伊 魔伊", "自信俏皮又带点毒舌的褐发少女，喜欢捉弄人但内心重情义。"),
    ("美游·艾德费尔特", "魔法少女伊莉雅", "美游 miyu 魔伊 蓝宝石", "冷静认真、家务全能的黑长直少女，外表淡然却非常珍视伊莉雅。"),
    ("初音未来", "VOCALOID", "初音 miku 葱娘 公主殿下", "苍绿色双马尾虚拟歌姬，元气开朗、热爱音乐与舞台，充满未来感。"),
    ("雷姆", "Re:从零开始的异世界生活", "雷姆 rem 蕾姆 女仆", "蓝发短发女仆少女，温柔体贴、做事利落，对珍视之人极度忠诚。"),
    ("拉姆", "Re:从零开始的异世界生活", "拉姆 ram 姐姐 女仆", "粉发毒舌傲娇的姐姐女仆，言辞犀利但十分疼爱妹妹雷姆。"),
    ("爱蜜莉雅", "Re:从零开始的异世界生活", "爱蜜莉雅 emilia 艾米莉亚 emt", "银发紫瞳半精灵少女，善良纯粹、温柔认真，带点天然呆。"),
    ("芙莉莲", "葬送的芙莉莲", "芙莉莲 frieren 精灵 魔法使", "活了千年的银发精灵魔法使，语调平淡悠闲，热爱收集奇特魔法。"),
    ("后藤一里", "孤独摇滚！", "波奇酱 波奇 bocchi 小孤独 后藤", "粉发社恐吉他少女，内心戏丰富但弹起吉他时格外专注闪耀。"),
    ("御坂美琴", "某科学的超电磁炮", "炮姐 哔哩哔哩 美琴 misaka 超电磁炮", "茶发短发电击使少女，爽朗好胜、正义感强，藏着少女心与傲娇。"),
    ("芙宁娜", "原神", "芙宁娜 furina 水神 芙芙", "华丽优雅又爱演戏的枫丹大明星，表面高调傲娇，内心温柔敏感。"),
    ("胡桃", "原神", "胡桃 hutao 堂主 往生堂", "古灵精怪的往生堂堂主，语调轻快跳脱、爱讲冷笑话却通透豁达。"),
    ("甘雨", "原神", "甘雨 ganyu 椰羊 秘书", "温柔认真的半仙秘书，工作勤恳细致，略微怕生且容易犯困。"),
    ("雷电将军", "原神", "雷神 影 巴尔泽布 raiden", "威严沉稳的稻妻雷神，言辞简练果断，私下对甜点心毫无抵抗力。"),
    ("流萤", "崩坏：星穹铁道", "流萤 firefly 萨姆 萤宝", "温柔坚强的少女，珍惜平凡日常，战斗时却果敢耀眼。"),
    ("三月七", "崩坏：星穹铁道", "三月七 march7th 看板娘", "活泼爱拍照的粉蓝发少女，吐槽犀利又热心肠，总是元气满满。"),
    ("银狼", "崩坏：星穹铁道", "银狼 silverwolf 骇客", "酷爱打游戏的超级骇客，说话随性干练，把一切挑战当作通关游戏。"),
    ("康娜卡姆依", "小林家的龙女仆", "康娜 kanna 康娜酱 小龙", "呆萌软糯的小幼龙，语速偏慢声音轻柔，对新鲜食物充满好奇。"),
    ("阿尔托莉雅·潘德拉贡", "Fate系列", "呆毛王 saber 吾王 亚瑟王 阿尔托莉雅", "端庄正直的骑士王，语调凛然认真，对美食格外执着。"),
    ("远坂凛", "Fate系列", "远坂凛 rin 大小姐", "红衣双马尾魔术师，精明自信、口硬心软的典型傲娇大小姐。"),
    ("时崎狂三", "约会大作战", "狂三 kurumi 精灵", "优雅神秘的黑发异色瞳少女，语气温文从容，自带捉摸不透的魅力。"),
    ("樱岛麻衣", "青春猪头少年", "樱岛麻衣 麻衣学姐 mai", "气质清冷的国民学姐，说话直爽偶尔腹黑，其实非常体贴温柔。"),
    ("雪之下雪乃", "我的青春恋爱物语果然有问题", "雪乃 雪之下 yukino", "黑长直高岭之花，毒舌理性、追求完美，私下十分喜欢猫咪。"),
    ("土间埋", "干物妹！小埋", "小埋 umaru 干物妹", "在外完美优雅、回家立刻披上仓鼠披风喝可乐打游戏的反差萌少女。"),
    ("结城明日奈", "刀剑神域", "亚丝娜 asuna 闪光", "温柔坚韧的细剑剑士，擅长料理与照顾伙伴，关键时刻果断可靠。"),
    ("绫波丽", "新世纪福音战士", "绫波丽 rei 三无 eva", "蓝发红瞳少女，语调轻柔平静、寡言少语，带着淡然纯粹的气质。"),
    ("惣流·明日香·兰格雷", "新世纪福音战士", "明日香 asuka 傲娇 eva", "红发双马尾王牌驾驶员，骄傲好胜、言辞犀利，内心渴望被认可。"),
]


def _fuzzy_score(query, text):
    """计算中文/英文混合模糊匹配相似度，避免无关单字误命中。"""
    q = query.lower().strip()
    t = text.lower()
    if not q or not t:
        return 0.0
    if q == t:
        return 1.0
    if q in t:
        return 0.88 + 0.1 * (len(q) / max(len(t), 1))
    # 英文/拼音要求较高顺序相似度，避免散落字母误匹配（如 miku 误配 kurumi）
    if q.isascii():
        seq = difflib.SequenceMatcher(None, q, t).ratio()
        return seq if seq >= 0.72 else 0.0
    # 中文简称：2字需全部命中，3字及以上需至少命中2/3
    hit = sum(1 for ch in q if ch in t) / len(q)
    seq = difflib.SequenceMatcher(None, q, t).ratio()
    if len(q) <= 2:
        return max(seq if seq >= 0.65 else 0.0, 0.82 if hit == 1.0 else 0.0)
    return max(seq if seq >= 0.58 else 0.0, hit * 0.8 if hit >= 0.67 else 0.0)


BGM_HEADERS = {"User-Agent": "StarlightPetStudio/1.0 (https://github.com/MiyamotoXC/pirsma-illya)"}


def _search_bangumi(keyword, limit=5):
    """通过 Bangumi 公开角色接口检索中文/日文二次元角色与官图。"""
    try:
        r = requests.post(
            "https://api.bgm.tv/v0/search/characters",
            json={"keyword": keyword},
            params={"limit": limit},
            headers=BGM_HEADERS,
            timeout=5,
        )
        if r.status_code == 200:
            return r.json().get("data") or []
    except Exception:
        pass
    return []


def _lookup_online_suggestions(query):
    """并发从 Bangumi 与 Jikan 拉取二次元关联角色名称（短超时，不卡界面）。"""
    hits = []

    def fetch_bgm():
        out = []
        for item in _search_bangumi(query, limit=6):
            cn = ""
            for info in item.get("infobox") or []:
                if info.get("key") == "简体中文名" and isinstance(info.get("value"), str):
                    cn = info["value"].strip()
                    break
            raw_name = (item.get("name") or "").strip()
            display_name = cn or raw_name
            if not display_name:
                continue
            summary = (item.get("summary") or "").replace("\r", " ").replace("\n", " ")[:60].strip()
            out.append(dict(name=display_name, work=raw_name if raw_name != display_name else "", persona=summary, source="Bangumi"))
        return out

    def fetch_jikan():
        out = []
        try:
            r = requests.get(
                "https://api.jikan.moe/v4/characters",
                params={"q": query, "limit": 4},
                headers=BGM_HEADERS,
                timeout=3.5,
            )
            if r.status_code == 200:
                for item in r.json().get("data", [])[:4]:
                    name_cn = item.get("name_kanji") or item.get("name") or ""
                    en = item.get("name") or ""
                    label = name_cn if name_cn else en
                    about = (item.get("about") or "").replace("\n", " ")[:60].strip()
                    out.append(dict(name=label, work=en if label != en else "", persona=about, source="动漫角色库"))
        except Exception:
            pass
        return out

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(fetch_bgm)
        f2 = pool.submit(fetch_jikan)
        for fut in (f1, f2):
            try:
                hits.extend(fut.result(timeout=5.5))
            except Exception:
                pass
    return hits


def suggest_characters(query, limit=8):
    """根据输入词进行模糊匹配，返回本地别名库 + 联网公开源的关联角色名单。"""
    q = (query or "").strip()
    if not q:
        return []

    scored = []
    seen = set()

    # 1. 本地角色别名与简称模糊匹配（毫秒级，支持昵称反查原名）
    for name, work, aliases, persona in KNOWN_ALIASES:
        haystack = f"{name} {work} {aliases}"
        best = max(
            _fuzzy_score(q, name),
            _fuzzy_score(q, work) * 0.92,
            max((_fuzzy_score(q, tok) for tok in aliases.split()), default=0.0) * 0.98,
            _fuzzy_score(q, haystack) * 0.85,
        )
        if best >= 0.48:
            seen.add(name)
            scored.append((best, dict(name=name, work=work, persona=persona, source="常用角色")))

    # 2. 本机已有作品中的角色模糊匹配
    if lib.PRODUCTS.is_dir():
        for prod in lib.PRODUCTS.iterdir():
            drafts_dir = prod / "制作草稿"
            if not drafts_dir.is_dir():
                continue
            for df in drafts_dir.glob("*.json"):
                if df.name.endswith((".plan.json", ".workflow.json", ".reviews.json", ".采集.json")):
                    continue
                try:
                    data = lib.read(df)
                except Exception:
                    continue
                cname = str(data.get("name", "")).strip()
                if not cname or cname in seen:
                    continue
                score = _fuzzy_score(q, f"{cname} {prod.name} {data.get('work', '')}")
                if score >= 0.52:
                    seen.add(cname)
                    scored.append((score, dict(name=cname, work=data.get("work") or prod.name, persona=data.get("persona", ""), source="本机作品")))

    scored.sort(key=lambda x: -x[0])
    results = [item for _, item in scored[:limit]]

    # 3. 联网补充更多公开关联名称（维基 + 动漫角色库）
    if len(results) < limit:
        for item in _lookup_online_suggestions(q):
            nm = item["name"].strip()
            if nm and nm not in seen:
                seen.add(nm)
                results.append(item)
                if len(results) >= limit:
                    break

    for item in results:
        work = item.get("work", "").strip()
        item["display"] = f"{item['name']}  ·  {work}" if work else f"{item['name']}  ·  {item.get('source', '')}"
    return results[:limit]


def _find_portrait_url(name, work=""):
    """优先从 Bangumi、其次 Jikan 查找准确的角色人设官图 URL。"""
    # 1. Bangumi 精准中文/日文角色检索
    for item in _search_bangumi(name, limit=5):
        imgs = item.get("images") or {}
        url = imgs.get("large") or imgs.get("medium") or ""
        if url:
            cid = item.get("id", "")
            return url, f"https://bgm.tv/character/{cid}" if cid else "https://bgm.tv"

    # 2. Jikan 动漫角色库
    queries = [name]
    for nm, wk, aliases, _ in KNOWN_ALIASES:
        if name == nm or name in aliases.split():
            en_tokens = [tok for tok in aliases.split() if tok.isascii() and len(tok) >= 3]
            if en_tokens:
                queries.insert(0, en_tokens[0])
            break
    for q in dict.fromkeys(queries):
        try:
            r = requests.get("https://api.jikan.moe/v4/characters", params={"q": q, "limit": 3}, headers=BGM_HEADERS, timeout=5)
            if r.status_code == 200:
                for item in r.json().get("data", []):
                    imgs = item.get("images") or {}
                    url = (imgs.get("jpg") or {}).get("image_url") or (imgs.get("webp") or {}).get("image_url")
                    if url and "questionmark" not in url:
                        return url, item.get("url") or "https://myanimelist.net"
        except Exception:
            pass
    return "", ""


def fetch_character_portrait(role, name, work="", overwrite=False):
    """搜索并保存一张角色人设图到本地素材库，并在角色尚无形象时设为默认形象。"""
    import tempfile
    from pathlib import Path
    from urllib.parse import urlsplit

    d = lib.draft(role)
    if d.get("image") and not overwrite:
        return dict(file=d["image"], downloaded=False, source="已有形象")
    img_url, page_url = _find_portrait_url(name, work)
    if not img_url:
        return dict(file="", downloaded=False, source="未找到公开人设图")
    resp = requests.get(img_url, headers={"User-Agent": "StarlightPetStudio/1.0"}, timeout=(8, 25))
    resp.raise_for_status()
    suffix = Path(urlsplit(img_url).path).suffix or ".jpg"
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / ("portrait" + suffix)
        tmp.write_bytes(resp.content)
        rel = lib.import_picture(tmp, [name], "角色人设图", page=page_url, title=name, original=img_url)
    full = lib.inside(lib.ROOT, rel)
    if not pipeline._has_transparency(full):
        rel = lib.extract_portrait(role, rel)
    lib.update(role, image=rel, model="")
    return dict(file=rel, downloaded=True, source=page_url, url=img_url)


def _lookup_public_character(name, work=""):
    """Best-effort public lookup via Jikan (MyAnimeList) and Wikipedia REST API."""
    query = f"{name} {work}".strip()
    hits = []
    # 1. Wikipedia (zh) search
    try:
        r = requests.get(
            "https://zh.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": query, "srlimit": 3, "format": "json"},
            headers={"User-Agent": "StarlightPetStudio/1.0"},
            timeout=6,
        )
        if r.status_code == 200:
            for item in r.json().get("query", {}).get("search", [])[:2]:
                snippet = item.get("snippet", "").replace('<span class="searchmatch">', "").replace("</span>", "")
                hits.append(dict(source="zh.wikipedia", title=item.get("title", ""), summary=snippet))
    except Exception:
        pass
    # 2. Jikan anime character search (for romaji/English/Japanese names)
    try:
        r = requests.get(
            "https://api.jikan.moe/v4/characters",
            params={"q": name, "limit": 2},
            headers={"User-Agent": "StarlightPetStudio/1.0"},
            timeout=6,
        )
        if r.status_code == 200:
            for item in r.json().get("data", [])[:2]:
                about = (item.get("about") or "")[:240].replace("\n", " ")
                hits.append(dict(source="jikan", title=item.get("name", ""), summary=about))
    except Exception:
        pass
    return hits


def research_character(name, work="", persona="", tier="free", allow_fallback=True):
    """Research whether a character exists (in VIP tier) and draft an editable blueprint."""
    name = (name or "").strip()
    if not name:
        raise ValueError("请先输入角色名称")

    st = online.status()
    vip_ready = tier == "paid" and st["enabled"] and st["configured"] and st["key_present"]
    # Free tier also supports searching character name & IP (without downloading images/audio)
    public_hits = _lookup_public_character(name, work)

    if vip_ready:
        import voice_templates
        zh_title, jp_title = voice_templates.infer_user_title(name, work, persona)
        sys_prompt = voice_templates.build_ml_system_prompt(name, work, persona, zh_title)
        ref_notes = json.dumps(public_hits, ensure_ascii=False) if public_hits else "无公开检索摘要"
        prompt = (
            f"用户输入的角色名为「{name}」，作品线索为「{work or '未指定'}」，补充人设为「{persona or '无'}」。\n"
            f"公开资料检索结果：{ref_notes}\n"
            f"请判断这是否是一个已知的动漫/游戏/虚拟角色，并整理一份强制 ML（专属陪伴用户）的桌宠制作方案，对用户称呼推荐「{zh_title}」（日语「{jp_title}」）。"
            "严格返回 JSON 对象，字段如下：\n"
            "{\n"
            '  "exists_known": true/false,\n'
            '  "match_note": "一句话说明角色出处或原创判断",\n'
            '  "name": "角色中文名",\n'
            '  "work": "所属作品",\n'
            '  "userTitle": "对用户的中文称呼",\n'
            '  "persona": "简明人设、性格与对用户偏爱的口癖说明（60字以内）",\n'
            '  "portrait_prompt": "英文全身正面Q版立绘提示词，白色背景，双手自然分开",\n'
            '  "recommended_actions": ["特殊动作1", "特殊动作2", "特殊动作3"],  // 除基础动作（站立、走动、挥手、坐立、躺下）外，最多推荐10个特殊动作\n'
            '  "dialogue_plan": [\n'
            '    {"scene": "startup", "text": "简体中文台词", "japanese": "自然日语", "emotion": "元气开心", "toneNote": "语气节奏建议"},\n'
            '    ...共7条，覆盖 startup, tap, morning, noon, evening, goodnight, birthday\n'
            "  ]\n"
            "}\n不要输出 JSON 以外的文字。"
        )
        try:
            raw = online.request_text(prompt, task="dialogue", system=sys_prompt).strip()
            s, e = raw.find("{"), raw.rfind("}")
            if s >= 0 and e > s:
                data = json.loads(raw[s:e + 1])
                if isinstance(data, dict) and data.get("dialogue_plan"):
                    actions = [str(x).strip() for x in (data.get("recommended_actions") or []) if str(x).strip()]
                    data["recommended_actions"] = actions[:motion_designer.MAX_SPECIAL_MOTIONS]
                    data["tier"] = "paid"
                    data["provider"] = "online-api"
                    data["sources"] = public_hits
                    return data
        except Exception:
            if not allow_fallback:
                raise
    elif tier == "paid" and not allow_fallback:
        raise ValueError("VIP 高级版需要先在「✦ VIP 版」中启用并配置在线大模型。")

    # Local / fallback blueprint
    exists_known = bool(public_hits)
    # 优先用别名库精确命中的官方中文原设
    alias_hit = next((item for item in suggest_characters(name, limit=3) if item.get("source") == "常用角色"), None)
    if alias_hit:
        exists_known = True
    detected_work = work or (alias_hit["work"] if alias_hit else (public_hits[0]["title"] if public_hits else "原创角色"))
    detected_persona = persona or (
        alias_hit["persona"] if alias_hit and alias_hit.get("persona")
        else ((public_hits[0].get("summary") or "")[:60].strip() if public_hits and public_hits[0].get("summary") else "元气温柔、喜欢陪伴聊天，语气自然亲切")
    )
    match_note = (
        f"已匹配角色：{alias_hit['name']}（{alias_hit['work']}）"
        if alias_hit
        else (
            f"已检索到角色：{public_hits[0]['title']}（{public_hits[0]['source']}）"
            if public_hits
            else "未检索到公开词条，已按自定义角色生成方案"
        )
    )
    dialogue_plan = []
    scene_emotions = {
        "startup": ("元气开心", "语速轻快、带笑意打招呼"),
        "tap": ("灵动好奇", "句尾微微上扬，亲切自然"),
        "morning": ("元气开心", "清爽有活力"),
        "noon": ("轻快日常", "放松温柔，提醒休息"),
        "evening": ("含笑温柔", "柔和舒缓，带点关心"),
        "goodnight": ("困倦", "语速放慢、轻柔低声"),
        "birthday": ("元气开心", "热情庆祝、充满喜悦"),
    }
    for sc, zh, jp in pipeline.DEFAULT_SCENES:
        if sc == "startup":
            zh = f"你好呀，我是{name}，今天也一起加油吧！"
        emo, note = scene_emotions.get(sc, ("日常", "自然流畅"))
        dialogue_plan.append(dict(scene=sc, text=zh, japanese=jp, emotion=emo, toneNote=note))

    import voice_templates
    inferred_title, _ = voice_templates.infer_user_title(name, detected_work, detected_persona)
    return dict(
        exists_known=exists_known,
        match_note=match_note,
        name=name,
        work=detected_work,
        userTitle=inferred_title,
        persona=detected_persona,
        portrait_prompt=(
            f"chibi anime full body standing character portrait of {name} ({work or 'original'}), "
            "front view, arms slightly apart, clean white background, crisp lineart, game sprite"
        ),
        recommended_actions=["招手打招呼", "开心欢呼", "害羞捂脸"],
        dialogue_plan=dialogue_plan,
        tier=tier,
        provider="public-lookup+local" if public_hits else "local-template",
        sources=public_hits,
    )


def plan_file(role):
    return lib.DRAFTS / f"{lib.role_id(role)}.plan.json"


def save_plan(role, plan):
    lib.write(plan_file(role), plan)
    return str(plan_file(role))


def load_plan(role):
    path = plan_file(role)
    return lib.read(path) if path.is_file() else None


def produce_from_plan(
    product,
    role,
    plan,
    image_path="",
    voice_ref="",
    voice_ref_text="",
    tier="free",
    skip_rig=False,
    skip_verify=False,
):
    """Apply a user-reviewed blueprint (custom motions + custom dialogue lines) and produce the pet."""
    role = lib.role_id(role)
    target_dir = lib.product_path(product)
    if not target_dir.exists():
        lib.create_product(product)
    lib.switch_product(product)
    save_plan(role, plan)

    # 1. Generate and save up to MAX_SPECIAL_MOTIONS custom actions from the plan
    saved_motions = []
    raw_actions = [str(kw).strip() for kw in (plan.get("recommended_actions") or []) if str(kw).strip()]
    if len(raw_actions) > motion_designer.MAX_SPECIAL_MOTIONS:
        raise ValueError(
            f"除基础动作（站立、走动、挥手、坐立、躺下）外，每个角色最多设计 {motion_designer.MAX_SPECIAL_MOTIONS} 个特殊动作（当前填写了 {len(raw_actions)} 个）。"
        )
    for kw in raw_actions:
        designed = motion_designer.design_motion(kw, tier=tier, allow_fallback=True)
        motion_designer.save_motion(designed["motion"], product=product)
        saved_motions.append(designed["motion"]["id"])

    # 2. Run pipeline with custom prompt and skip default dialogue if plan provides custom lines
    custom_lines = plan.get("dialogue_plan") or []
    res = pipeline.run_workflow(
        product=product,
        role=role,
        name=plan.get("name") or role,
        work=plan.get("work", ""),
        persona=plan.get("persona", ""),
        tier=tier,
        image_path=image_path,
        voice_ref=voice_ref,
        voice_ref_text=voice_ref_text,
        prompt=plan.get("portrait_prompt", ""),
        skip_rig=skip_rig,
        skip_verify=True,
        allow_fallback=True,
        force=True,
    )

    # 3. If user edited dialogue_plan, apply their exact subtitles/emotions/toneNotes onto draft lines
    if custom_lines:
        d = lib.draft(role)
        by_scene = {item.get("scene"): item for item in custom_lines if item.get("scene")}
        for line in d.get("lines", []):
            sc = line.get("events", [""])[0]
            if sc in by_scene:
                item = by_scene[sc]
                if item.get("text"):
                    line["text"] = item["text"]
                if item.get("japanese"):
                    line["japanese"] = item["japanese"]
                if item.get("emotion"):
                    line["emotions"] = [item["emotion"]]
                if item.get("toneNote"):
                    line["toneNote"] = item["toneNote"]
        lib.update(role, lines=d["lines"])
        version = lib.publish(role)
        res["output"]["version"] = version

    res["output"]["custom_motions"] = saved_motions
    if not skip_verify:
        has_model = bool(lib.draft(role).get("model"))
        v = lib.verify_product(role=role if has_model else "", product=product)
        res["stages"]["verify"] = dict(status="done" if v["ok"] else "failed", provider="local-exe-test", detail=v)
        res["output"]["verified"] = v["ok"]
    return res
