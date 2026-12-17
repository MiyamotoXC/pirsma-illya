"""WPF 工作台与本地 Python 引擎的统一 JSON 桥接入口。"""
import json
import os
from pathlib import Path
import sys
import tempfile

import emotion as emo
import library as lib
import motion_designer
import motion_editor
import online
import pipeline
import planner
import providers as api
import theme_designer
import voice_templates

ROLE_CN = {"illya": "伊莉雅", "kuro": "小黑", "miyu": "美游"}


def _list_products():
    items = []
    for p in sorted(lib.PRODUCTS.iterdir(), key=lambda x: x.name):
        if p.is_dir() and (p / "角色包/active.json").is_file():
            items.append(p.name)
    return items


def _list_roles():
    active = lib.read(lib.PACKS / "active.json") if (lib.PACKS / "active.json").is_file() else {}
    roles = list(active.keys())
    if lib.DRAFTS.is_dir():
        for path in sorted(lib.DRAFTS.glob("*.json")):
            if path.name.endswith((".plan.json", ".workflow.json", ".reviews.json", ".采集.json")):
                continue
            data = lib.read(path)
            if path.stem not in roles and isinstance(data, dict) and data.get("id") == path.stem:
                roles.append(path.stem)
    if not roles:
        roles = ["pet"]
    return [dict(id=r, label=ROLE_CN.get(r, lib.draft(r).get("name") or r)) for r in roles]


def _get_state(role=""):
    roles = _list_roles()
    rid = role or roles[0]["id"]
    d = lib.draft(rid)
    portrait_rel = d.get("image", "")
    portrait_abs = ""
    if portrait_rel:
        cand = lib.inside(lib.ROOT, portrait_rel)
        if cand.is_file():
            portrait_abs = str(cand)

    images = []
    if lib.INDEX.is_file():
        for row in lib.read(lib.INDEX):
            rel = row.get("file", "")
            full = lib.inside(lib.ROOT, rel) if rel else None
            if full and full.is_file():
                images.append(dict(file=rel, name=full.name, path=str(full)))

    lines = []
    for l in d.get("lines", []):
        audio_rel = l.get("audio", "")
        audio_abs = ""
        if audio_rel:
            p = lib.inside(lib.ROOT, audio_rel)
            if p.is_file():
                audio_abs = str(p)
        lines.append(
            dict(
                id=l.get("id", ""),
                text=l.get("text", ""),
                japanese=l.get("japanese", ""),
                scene=l["events"][0] if l.get("events") else "custom",
                emotion=l["emotions"][0] if l.get("emotions") else "自动判断",
                toneNote=l.get("toneNote", ""),
                rating=int(l.get("rating") or 0),
                reviewNote=l.get("reviewNote", ""),
                origin=l.get("origin", "原声"),
                audioPath=audio_abs,
            )
        )

    ref_audio = ""
    preferred = api.preferred_gsv(rid)
    if preferred and preferred.is_file():
        ref_audio = str(preferred)
    else:
        selected = lib.ROOT / "日语原声/已选声线/声线.json"
        if selected.is_file():
            entry = lib.read(selected).get(rid)
            if entry:
                cand = selected.parent / entry["sample"]
                if cand.is_file():
                    ref_audio = str(cand)

    motions = motion_designer.list_motions_zh()
    custom_count = sum(1 for m in motions if m["is_custom"])
    greet_index = lib.ROOT / "日语原声" / "开场与告别" / "lines.json"
    greet_bank = lib.read(greet_index).get(rid, {}) if greet_index.is_file() else {}
    cfg = online.settings()
    st = online.status()

    icon_file = lib.BASE / "桌宠.ico"
    return dict(
        product=lib.BASE.name,
        productDir=str(lib.BASE),
        exePath=str(lib.BASE / "桌宠.exe"),
        iconPath=str(icon_file) if icon_file.is_file() else "",
        theme=lib.get_theme(),
        themes=lib.THEMES,
        products=_list_products(),
        knownCharacters=[
            dict(
                name=nm, work=wk, aliases=al, persona=ps,
                userTitle=voice_templates.infer_user_title(nm, wk, ps)[0],
                source="常用角色",
            )
            for nm, wk, al, ps in planner.KNOWN_ALIASES
        ],
        devMode=lib.is_dev_mode(),
        teamProduct=(lib.BASE.name == "魔伊"),
        roles=roles,
        role=rid,
        name=d.get("name", ""),
        persona=d.get("persona", ""),
        userTitle=d.get("userTitle") or voice_templates.infer_user_title(d.get("name", ""), d.get("work", ""), d.get("persona", ""))[0],
        portraitRel=portrait_rel,
        portraitPath=portrait_abs,
        artHistory=lib.list_art_history(rid),
        hasModel=bool(d.get("model")),
        published=bool(lib.read(lib.PACKS / "active.json")) if (lib.PACKS / "active.json").is_file() else False,
        images=images,
        lines=lines,
        greetingCount=len(greet_bank),
        refAudio=ref_audio,
        emotions=["自动判断"] + list(emo.PROFILES.keys()),
        basicMotions=[zh for _, zh in motion_designer.BASIC_MOTION_LABELS],
        motions=motions,
        customMotionCount=custom_count,
        customMotionLimit=motion_designer.MAX_SPECIAL_MOTIONS,
        onlineStatus=st,
        onlineConfig=dict(
            enabled=cfg.get("enabled") is True,
            endpoint=cfg.get("endpoint", ""),
            model=cfg.get("model", ""),
            api_key=cfg.get("api_key", ""),
        ),
    )


def handle(req):
    action = req.get("action", "")
    product = req.get("product", "")
    if product and action != "create_product":
        lib.switch_product(product)

    role = req.get("role", "")

    if action == "state":
        return _get_state(role)

    if action == "create_product":
        name = str(req.get("name", "")).strip()
        created = lib.create_product(name)
        lib.switch_product(created.name)
        return _get_state("pet")

    if action == "suggest_characters":
        query = str(req.get("query", "")).strip()
        return dict(items=planner.suggest_characters(query, limit=int(req.get("limit", 8))))

    if action == "select_character":
        name = str(req.get("name", "")).strip()
        work = str(req.get("work", "")).strip()
        persona = str(req.get("persona", "")).strip()
        user_title = str(req.get("userTitle", "")).strip() or voice_templates.infer_user_title(name, work, persona)[0]
        if not name:
            raise ValueError("请先输入桌宠名字")
        lib.update(role, name=name, work=work, persona=persona, userTitle=user_title)
        portrait_res = dict(downloaded=False, source="")
        # 开发者版或已启用 VIP 接口时，搜索/选定角色同时自动抓取一张人设图
        if lib.is_dev_mode() or online.status().get("enabled"):
            try:
                portrait_res = planner.fetch_character_portrait(role, name, work, overwrite=bool(req.get("refreshPortrait", False)))
            except Exception as exc:
                portrait_res = dict(downloaded=False, source="人设图获取失败：" + str(exc))
        return dict(portrait=portrait_res, state=_get_state(role))

    if action == "search_character":
        name = str(req.get("name", "")).strip()
        persona = str(req.get("persona", "")).strip()
        tier = "paid" if online.status().get("enabled") else "free"
        plan = planner.research_character(name, persona=persona, tier=tier, allow_fallback=True)
        return dict(plan=plan, state=_get_state(role))

    if action == "save_character":
        name = str(req.get("name", "")).strip()
        if not name:
            raise ValueError("请填写桌宠名字")
        persona = str(req.get("persona", "")).strip()
        d_old = lib.draft(role)
        user_title = str(req.get("userTitle", "")).strip() or voice_templates.infer_user_title(name, d_old.get("work", ""), persona)[0]
        lib.update(role, name=name, persona=persona, userTitle=user_title)
        return _get_state(role)

    if action == "publish_character":
        name = str(req.get("name", "")).strip()
        if not name:
            raise ValueError("请先填写桌宠名字")
        persona = str(req.get("persona", "")).strip()
        d_old = lib.draft(role)
        user_title = str(req.get("userTitle", "")).strip() or voice_templates.infer_user_title(name, d_old.get("work", ""), persona)[0]
        lib.update(role, name=name, persona=persona, userTitle=user_title)
        d = lib.draft(role)
        tier = "paid" if online.status().get("enabled") else "free"
        # 开发者版缺立绘/语音时直接走全自动生成流水线，无需手动补素材
        if not d.get("image"):
            if not lib.is_dev_mode():
                raise ValueError("请先在「形象」页面上传并选择一张角色立绘")
            res = pipeline.run_workflow(
                product=lib.BASE.name,
                role=role,
                name=name,
                work=d.get("work", ""),
                persona=persona,
                user_title=user_title,
                tier=tier,
                skip_verify=True,
                allow_fallback=True,
                force=True,
            )
            return dict(version=res["output"]["version"], exePath=res["output"]["exe"], state=_get_state(role))
        # 非魔伊作品若立绘尚未做 Q 版化处理，自动基于当前选定立绘生成 Q 版透明形象
        if lib.BASE.name != "魔伊" and not d.get("chibiReady"):
            api.stylize_chibi(role, d["image"], name=name)
            d = lib.draft(role)
        # 确保立绘已提取为透明形象后再自动绑定
        img_full = lib.inside(lib.ROOT, d["image"])
        if not pipeline._has_transparency(img_full):
            transparent_rel = lib.extract_portrait(role, d["image"])
            lib.update(role, image=transparent_rel, model="")
            d = lib.draft(role)
        if not d.get("model"):
            lib.auto_rig(role)
        # 自动补齐本作品独立的基础日常与 22 条开场/告别/节日问候包
        greet_index = lib.ROOT / "日语原声" / "开场与告别" / "lines.json"
        has_greetings = greet_index.is_file() and bool(lib.read(greet_index).get(role))
        if not lib.draft(role).get("lines") or not has_greetings:
            voice_templates.generate_base_voice_pack(
                role=role, name=name, work=d.get("work", ""), persona=persona, user_title=user_title,
                use_api=(tier == "paid"), overwrite_greetings=not has_greetings,
            )
        version = lib.publish(role)
        return dict(version=version, exePath=str(lib.BASE / "桌宠.exe"), state=_get_state(role))

    if action == "upload_images":
        files = req.get("files") or []
        name = str(req.get("name", "")).strip() or role
        auto_extract = bool(req.get("autoExtract", False))
        added = []
        for f in files:
            rel = lib.import_picture(Path(f), [name])
            if auto_extract:
                full = lib.inside(lib.ROOT, rel)
                if not pipeline._has_transparency(full):
                    rel = lib.extract_portrait(role, rel)
            added.append(rel)
        first_path = str(lib.inside(lib.ROOT, added[0])) if added else ""
        return dict(added=added, firstFile=added[0] if added else "", firstPath=first_path, state=_get_state(role))

    if action == "set_portrait":
        rel = str(req.get("file", "")).strip()
        if not rel:
            raise ValueError("请先选择要设定的形象图片")
        is_chibi = bool(req.get("chibiReady", False))
        lib.update(role, image=rel, model="", chibiReady=is_chibi)
        lib.record_art_history(role, rel, mode="chibi" if is_chibi else "saved", note="已保存为正式形象")
        return _get_state(role)

    if action == "extract_character":
        rel = str(req.get("file", "")).strip()
        if not rel:
            raise ValueError("请先上传或选择一张图片")
        commit = bool(req.get("commit", False))
        lib.record_art_history(role, rel, mode="raw", note="提取前原图")
        out = lib.extract_portrait(role, rel)
        lib.record_art_history(role, out, mode="extracted", note="智能提取透明形象")
        if commit:
            lib.update(role, image=out, model="", chibiReady=False)
        return dict(file=out, path=str(lib.inside(lib.ROOT, out)), state=_get_state(role))

    if action == "stylize_chibi":
        rel = str(req.get("file", "")).strip() or lib.draft(role).get("image", "")
        if not rel:
            raise ValueError("请先上传或选择一张参考立绘")
        commit = bool(req.get("commit", False))
        lib.record_art_history(role, rel, mode="raw", note="转 Q 版前原图")
        out = api.stylize_chibi(
            role, rel, name=str(req.get("name", "")).strip(),
            extra_prompt=str(req.get("prompt", "")).strip(), commit=commit,
        )
        lib.record_art_history(role, out, mode="chibi", note="魔伊标准 Q 版形象")
        return dict(file=out, path=str(lib.inside(lib.ROOT, out)), state=_get_state(role))

    if action == "edit_image_by_text":
        rel = str(req.get("file", "")).strip() or lib.draft(role).get("image", "")
        if not rel:
            raise ValueError("请先上传或选择一张参考图片")
        inst = str(req.get("instruction", "")).strip()
        chibi = bool(req.get("chibi", True))
        lib.record_art_history(role, rel, mode="raw", note="修改前版本")
        out = api.edit_image_by_text(
            role, rel,
            instruction=inst,
            name=str(req.get("name", "")).strip(),
            chibi=chibi,
            commit=bool(req.get("commit", False)),
        )
        lib.record_art_history(role, out, mode="chibi" if chibi else "edited", note="文字改图：" + inst[:20])
        return dict(file=out, path=str(lib.inside(lib.ROOT, out)), state=_get_state(role))

    if action == "list_art_history":
        return dict(history=lib.list_art_history(role))

    if action == "delete_art_history":
        hid = str(req.get("id", "")).strip()
        return dict(history=lib.delete_art_history(role, hid), state=_get_state(role))

    if action == "delete_images":
        files = req.get("files") or []
        res = lib.delete_pictures(files)
        return dict(removed=res["removed"], state=_get_state(role))

    if action == "delete_voices":
        line_ids = req.get("lineIds") or []
        res = lib.delete_voices(role, line_ids)
        return dict(removed=res["removed"], state=_get_state(role))

    if action == "search_images":
        tier = "paid" if online.status().get("enabled") else "free"
        res = api.search_image_candidates(role, req.get("name") or role, req.get("requirement", ""), count=int(req.get("count", 12)), tier=tier)
        return dict(result=res)

    if action == "download_images":
        res = api.download_selected_images(role, req.get("name") or role, req.get("urls") or [], requirement=str(req.get("requirement", "")).strip())
        return dict(result=res, state=_get_state(role))

    if action == "search_audio":
        tier = "paid" if online.status().get("enabled") else "free"
        res = api.vip_search_audio(role, req.get("name") or role, req.get("requirement", ""), tier=tier)
        return dict(result=res, state=_get_state(role))

    if action == "translate_line":
        jp = api.translate(str(req.get("subtitle", "")).strip())
        return dict(japanese=jp)

    if action == "generate_base_pack":
        d = lib.draft(role)
        name = str(req.get("name", "")).strip() or d.get("name") or role
        persona = str(req.get("persona", "")).strip() or d.get("persona", "")
        user_title = str(req.get("userTitle", "")).strip() or d.get("userTitle", "")
        ref_audio = str(req.get("audio", "")).strip()
        pack = voice_templates.generate_base_voice_pack(
            role=role,
            name=name,
            work=d.get("work", ""),
            persona=persona,
            user_title=user_title,
            voice_ref=ref_audio if ref_audio and Path(ref_audio).is_file() else "",
            use_api=online.status().get("enabled"),
            overwrite_greetings=True,
        )
        return dict(pack=pack, state=_get_state(role))

    if action == "upload_voice":
        if not lib.is_dev_mode() and not online.status().get("enabled"):
            d = lib.draft(role)
            if any(l.get("isBase") for l in d.get("lines", [])):
                raise ValueError("额外定制台词为 VIP 功能，基础问候与互动台词已免费内置。")
        emo_val = str(req.get("emotion", "")).strip()
        emotions = [emo_val] if emo_val and emo_val != "自动判断" else None
        lib.add_voice(
            role,
            str(req.get("audio", "")).strip(),
            str(req.get("subtitle", "")).strip(),
            scene=str(req.get("scene", "custom")).strip(),
            japanese=str(req.get("japanese", "")).strip(),
            emotions=emotions,
            tone_note=str(req.get("toneNote", "")).strip(),
        )
        return _get_state(role)

    if action == "synth_voice":
        if not lib.is_dev_mode() and not online.status().get("enabled"):
            d = lib.draft(role)
            if any(l.get("isBase") for l in d.get("lines", [])):
                raise ValueError("额外定制台词合成为 VIP 功能，基础问候与互动台词已免费内置。")
        emo_val = str(req.get("emotion", "")).strip()
        emo_override = "" if emo_val == "自动判断" else emo_val
        backend = "gsv-local" if api.preferred_gsv(role) else "qwen-local"
        api.synth(
            role,
            str(req.get("audio", "")).strip(),
            str(req.get("japanese", "")).strip(),
            str(req.get("subtitle", "")).strip(),
            scene=str(req.get("scene", "custom")).strip(),
            backend=backend,
            emotion_override=emo_override,
            tone_note=str(req.get("toneNote", "")).strip(),
        )
        return _get_state(role)

    if action == "rate_voice":
        lib.rate_voice(
            role,
            str(req.get("lineId", "")).strip(),
            int(req.get("rating", 5)),
            review_note=str(req.get("reviewNote", "")).strip(),
            tone_note=str(req.get("toneNote", "")).strip(),
            emotion=str(req.get("emotion", "")).strip(),
        )
        return _get_state(role)

    if action == "design_motion":
        desc = str(req.get("description", "")).strip()
        sec_raw = str(req.get("seconds", "")).strip()
        sec = float(sec_raw) if sec_raw else None
        tier = "paid" if online.status().get("enabled") else "free"
        designed = motion_designer.design_motion(desc, seconds=sec, loop=bool(req.get("loop", False)), tier=tier, allow_fallback=True)
        saved = motion_designer.save_motion(designed["motion"])
        return dict(motion=saved["motion"], provider=designed["provider"], state=_get_state(role))

    if action == "delete_motion":
        motion_designer.delete_motion(str(req.get("motionId", "")).strip())
        return _get_state(role)

    if action == "preview_motion":
        mid = str(req.get("motionId", "")).strip()
        items = motion_designer.merged_motions()
        motion_editor.preview_motion(role, mid, items)
        return dict(ok=True)

    if action == "save_theme":
        lib.save_theme(str(req.get("themeId", "")).strip())
        return _get_state(role)

    if action == "design_theme":
        d = lib.draft(role)
        res = theme_designer.design_theme(
            str(req.get("requirement", "")).strip(),
            name=str(req.get("name", "")).strip() or d.get("name", ""),
            persona=str(req.get("persona", "")).strip() or d.get("persona", ""),
            use_api=online.status().get("enabled"),
        )
        saved = lib.save_custom_theme(res["theme"])
        return dict(theme=saved, provider=res["provider"], state=_get_state(role))

    if action == "save_custom_theme":
        saved = lib.save_custom_theme(req.get("theme") or {})
        return dict(theme=saved, state=_get_state(role))

    if action == "set_product_icon":
        src = str(req.get("imagePath", "")).strip()
        if not src:
            d = lib.draft(role)
            if not d.get("image"):
                raise ValueError("当前角色尚无立绘，请先上传图片")
            src = str(lib.inside(lib.ROOT, d["image"]))
        res = lib.set_product_icon(src)
        return dict(result=res, state=_get_state(role))

    if action == "save_online":
        online.save(
            bool(req.get("enabled", False)),
            str(req.get("endpoint", "")).strip(),
            str(req.get("model", "")).strip(),
            str(req.get("api_key", "")).strip(),
        )
        return _get_state(role)

    if action == "test_online":
        reply = online.request_text("请回复 OK")
        return dict(reply=reply)

    raise ValueError("未知操作：" + str(action))


def main():
    sys.stdin.reconfigure(encoding="utf8")
    sys.stdout.reconfigure(encoding="utf8")
    raw = sys.stdin.read().strip()
    req = json.loads(raw) if raw else {"action": "state"}
    try:
        data = handle(req)
        print(json.dumps({"ok": True, "data": data}, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
