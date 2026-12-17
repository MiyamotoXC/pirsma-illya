"""VIP character existence lookup & editable character blueprint planner."""
import json
import urllib.parse

import requests

import library as lib
import motion_designer
import online
import pipeline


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
        ref_notes = json.dumps(public_hits, ensure_ascii=False) if public_hits else "无公开检索摘要"
        prompt = (
            f"用户输入的角色名为「{name}」，作品线索为「{work or '未指定'}」，补充人设为「{persona or '无'}」。\n"
            f"公开资料检索结果：{ref_notes}\n"
            "请判断这是否是一个已知的动漫/游戏/虚拟角色，并整理一份桌宠制作基本方案。"
            "严格返回 JSON 对象，字段如下：\n"
            "{\n"
            '  "exists_known": true/false,\n'
            '  "match_note": "一句话说明角色出处或原创判断",\n'
            '  "name": "角色中文名",\n'
            '  "work": "所属作品",\n'
            '  "persona": "简明人设、性格与口癖说明（60字以内）",\n'
            '  "portrait_prompt": "英文全身正面Q版立绘提示词，白色背景，双手自然分开",\n'
            '  "recommended_actions": ["特殊动作1", "特殊动作2", "特殊动作3"],  // 除基础动作（站立、走动、挥手、坐立、躺下）外，最多推荐10个特殊动作\n'
            '  "dialogue_plan": [\n'
            '    {"scene": "startup", "text": "简体中文台词", "japanese": "自然日语", "emotion": "元气开心", "toneNote": "语气节奏建议"},\n'
            '    ...共7条，覆盖 startup, tap, morning, noon, evening, goodnight, birthday\n'
            "  ]\n"
            "}\n不要输出 JSON 以外的文字。"
        )
        try:
            raw = online.request_text(prompt, task="dialogue").strip()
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
    detected_work = work or (public_hits[0]["title"] if public_hits else "原创角色")
    detected_persona = persona or (
        (public_hits[0].get("summary") or "")[:60].strip()
        if public_hits and public_hits[0].get("summary")
        else "元气温柔、喜欢陪伴聊天，语气自然亲切"
    )
    match_note = (
        f"已检索到角色/IP：{public_hits[0]['title']}（{public_hits[0]['source']}），未填性格时已默认采用原设"
        if public_hits
        else "未检索到公开词条，已按自定义/原创角色生成基础方案"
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

    return dict(
        exists_known=exists_known,
        match_note=match_note,
        name=name,
        work=detected_work,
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
