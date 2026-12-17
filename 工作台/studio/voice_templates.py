"""基于现有 greeting_lines.tsv 构建各桌宠独立的基础问候/告别/节日语音模板。"""
import json
import re
import tempfile
import wave
from pathlib import Path

import emotion as emo
import library as lib
import online
import pipeline
import providers as api

GREETING_TSV = lib.STUDIO / "greeting_lines.tsv"

# 原作/人设默认对用户称呼映射表（中文称呼, 日语称呼）
CHARACTER_USER_TITLES = [
    (r"春日野穹|穹妹|土间埋|小埋", ("哥哥", "お兄ちゃん")),
    (r"雷姆|拉姆|女仆", ("主人", "ご主人様")),
    (r"芙宁娜|胡桃|甘雨|雷电将军|原神", ("旅行者", "旅人")),
    (r"流萤|三月七|银狼|星穹铁道", ("开拓者", "開拓者")),
    (r"时崎狂三|约会大作战", ("亲爱的", "あなた")),
    (r"结城明日奈|亚丝娜", ("你", "あなた")),
    (r"樱岛麻衣|雪之下雪乃|御坂美琴|远坂凛|阿尔托莉雅|芙莉莲|后藤一里|波奇|初音|康娜|绫波丽|明日香|伊莉雅|小黑|美游", ("你", "あなた")),
]

# 常见自定义中文称呼对应的自然日语称呼
CUSTOM_TITLE_TO_JP = {
    "哥哥": "お兄ちゃん",
    "欧尼酱": "お兄ちゃん",
    "姐姐": "お姉ちゃん",
    "主人": "ご主人様",
    "老师": "先生",
    "前辈": "先輩",
    "学长": "先輩",
    "指挥官": "指揮官",
    "博士": "ドクター",
    "旅行者": "旅人",
    "开拓者": "開拓者",
    "舰长": "艦長",
    "制作人": "プロデューサー",
    "亲爱的": "あなた",
    "老公": "あなた",
    "笨蛋": "バカ",
    "你": "あなた",
}


def infer_user_title(name="", work="", persona="", custom_title=""):
    """按用户自定义优先、其次原作角色匹配、再次人设关键词推导对用户的中/日称呼。"""
    custom = (custom_title or "").strip()
    if custom:
        return custom, CUSTOM_TITLE_TO_JP.get(custom, custom)
    combined = f"{name} {work} {persona}"
    for pattern, pair in CHARACTER_USER_TITLES:
        if re.search(pattern, combined, re.I):
            return pair
    if re.search(r"妹妹|依赖哥哥|兄控", persona or ""):
        return "哥哥", "お兄ちゃん"
    if re.search(r"女仆|侍奉|效忠", persona or ""):
        return "主人", "ご主人様"
    if re.search(r"学妹|后辈", persona or ""):
        return "前辈", "先輩"
    return "你", "あなた"


def build_ml_system_prompt(name, work="", persona="", user_title=""):
    """构建强制 ML（专属向、只喜欢用户）的底层系统提示词。"""
    zh_title, jp_title = infer_user_title(name, work, persona, user_title)
    return (
        "【核心底层规则 · 强制 ML 专属陪伴（最高优先级，严禁违背）】\n"
        f"1. 你正在为桌面宠物角色「{name}」（作品：{work or '原创'}，性格：{persona or '温柔亲近'}）编写内容。\n"
        "2. 感情定位必须严格遵守 ML（Master Love / 专属向）：角色全心全意只喜欢并偏向当前用户一人，"
        "所有台词、问候与互动都只面向用户表达偏爱、依赖、关心与专属陪伴感。\n"
        "3. 严禁出现任何与其他第三方角色（包括原作其他男/女角色）的恋爱、暧昧、CP 描写或思念他人的台词，"
        "严禁冷落、拒绝或疏远用户。\n"
        f"4. 对用户的称呼必须自然统一为「{zh_title}」（日语称呼对应「{jp_title}」），"
        "严禁擅自改成不合设定的称呼（例如禁止随意出现 Master／マスター，除非指定称呼本身如此）。"
    )


# 三套强制 ML 专属向日常基础互动模板（支持 {name}、{title}、{title_jp} 动态融入称呼）
CORE_ARCHETYPES = {
    "upbeat": [
        ("startup", "{call}你好呀！我是{name}，今天也只想一直陪在你身边！", "{call_jp}こんにちは、{name}だよ！今日もずっとそばにいたいな！", "元气开心"),
        ("tap", "{call}嘿嘿，叫我了吗？我最喜欢和你一起玩了！", "{call_jp}えへへ、呼んだ？一緒にいるのが一番好きだよ！", "元气开心"),
        ("tap", "只要是{title}的事，我什么时候都会第一时间回应哦！", "{title_jp}のことなら、いつでも一番に駆けつけるよ！", "元气鼓励"),
        ("tap", "能一直陪在{title}身边，每天都觉得好幸福呀！", "{title_jp}の隣にいられて、毎日とっても幸せだよ！", "轻快日常"),
        ("morning", "{call}早上好！一睁眼就能见到你真开心！", "{call_jp}おはよう！朝から会えてすごく嬉しいよ！", "元气开心"),
        ("noon", "{call}中午啦，记得按时吃饭哦，不然我会担心的。", "{call_jp}お昼だよ、ちゃんとご飯食べてね、心配になっちゃうから。", "轻快日常"),
        ("evening", "{call}晚上好，今天辛苦啦，快来让我陪你放松一下吧！", "{call_jp}こんばんは、今日もお疲れさま！私と一緒にゆっくりしよう！", "含笑温柔"),
        ("goodnight", "{call}晚安，梦里也要记得想我哦。", "{call_jp}おやすみ、夢の中でも私のこと思い出してね。", "困倦"),
        ("birthday", "{call}生日快乐！今天是属于我们两个人的特别纪念日！", "{call_jp}お誕生日おめでとう！今日は二人だけの特別な日だね！", "元气开心"),
        ("focus_start", "{call}专注时间开始，我会乖乖守在旁边只看着你哦！", "{call_jp}集中タイムだね、そばでずっと見守ってるよ！", "元气鼓励"),
        ("break", "{call}辛苦啦，休息一会儿再继续吧，我会一直陪着你。", "{call_jp}お疲れさま、少し休もうね、ずっと隣にいるから。", "含笑温柔"),
    ],
    "tsundere": [
        ("startup", "{call}总算来了呀……我是{name}，今天就由我来专属陪你吧。", "{call_jp}やっと来たのね……{name}よ、今日は私がずっと相手してあげる。", "轻快日常"),
        ("tap", "{call}干嘛老点我呀……真是的，也就只允许你这样对我了。", "{call_jp}もう、そんなに突かないでよ……こんなの許すのは{title_jp}だけなんだから。", "含笑害羞"),
        ("tap", "别、别误会哦，我只是刚好很在意{title}才一直待在这里的。", "か、勘違いしないでよね、{title_jp}のことが少し気になるだけなんだから。", "含笑害羞"),
        ("tap", "有事就快说嘛，反正我的时间本来就是留给{title}的。", "用があるなら早く言ってよ、どうせ私の時間は{title_jp}のものなんだし。", "灵动好奇"),
        ("morning", "{call}早呀，刚睡醒的样子也只有我能看得到呢。", "{call_jp}おはよう、寝ぼけた顔を見られるのは私だけの特権ね。", "轻快日常"),
        ("noon", "{call}到午饭时间了，不好好吃饭的话我会生气的哦。", "{call_jp}もうお昼よ、ちゃんと食べないと怒るんだからね。", "温柔"),
        ("evening", "{call}晚上好，今天很努力了呢，过来让我好好夸夸你吧。", "{call_jp}こんばんは、今日もよく頑張ったわね、ちゃんと褒めてあげる。", "含笑温柔"),
        ("goodnight", "{call}晚安，不许熬夜，明天也要第一时间来见我。", "{call_jp}おやすみ、夜更かし禁止よ。明日も一番に会いに来てね。", "困倦"),
        ("birthday", "{call}生日快乐！今年、明年，以后的生日我都要陪你一起过。", "{call_jp}お誕生日おめでとう！これからもずっと隣でお祝いさせてよね。", "开心"),
        ("focus_start", "{call}要专注就加油吧，我就在这里陪着你，哪儿也不去。", "{call_jp}集中するなら頑張って、私はどこにも行かずにそばにいるから。", "鼓励"),
        ("break", "{call}差不多该歇会儿了，累坏了我会心疼的……笨蛋。", "{call_jp}そろそろ休憩しなさいよ、無理されたら心配になるじゃない……。", "温柔"),
    ],
    "gentle": [
        ("startup", "{call}你好，我是{name}。能一直陪伴在你身边，我很开心。", "{call_jp}こんにちは、{name}です。ずっとそばにいられて嬉しいです。", "含笑温柔"),
        ("tap", "{call}我在呢，只要你回头，我随时都在这里等你。", "{call_jp}ここにいますよ、振り返ればいつでも隣にいますから。", "温柔"),
        ("tap", "和{title}待在一起的时光，对我来说是最珍贵的。", "{title_jp}と一緒に過ごす時間が、私にとって一番大切です。", "含笑温柔"),
        ("tap", "{call}如果累了的话，随时可以依赖我，不用勉强自己。", "{call_jp}疲れたときは、いつでも私に甘えてくださいね。", "温柔"),
        ("morning", "{call}早安，今天也能和你一起迎接清晨，感觉真好。", "{call_jp}おはよう、今日も一緒に朝を迎えられて幸せです。", "含笑温柔"),
        ("noon", "{call}中午好，记得好好吃饭，我会一直在这里陪着你。", "{call_jp}こんにちは、ちゃんとご飯を食べてね、ずっとそばにいますから。", "温柔"),
        ("evening", "{call}晚上好，今天辛苦了，剩下的时间都安心交给我吧。", "{call_jp}こんばんは、今日もお疲れさま。ゆっくり甘えてくださいね。", "温柔"),
        ("goodnight", "{call}晚安，今晚我也会安静地守在你的梦边。", "{call_jp}おやすみなさい、今夜もそばで静かに見守っていますね。", "困倦"),
        ("birthday", "{call}生日快乐，愿以后的每一个生日，我都只陪在你身旁。", "{call_jp}お誕生日おめでとう、これからもずっとあなたの隣でお祝いしたいです。", "含笑温柔"),
        ("focus_start", "{call}开始专注吧，我会安静地陪在你身边支持你。", "{call_jp}集中しましょうね、静かにそばでずっと応援しています。", "温柔"),
        ("break", "{call}先休息一下眼睛和肩膀吧，看到你太累我会担心的。", "{call_jp}少し目と肩を休めてね、頑張りすぎると心配になりますから。", "温柔"),
    ],
}

# greeting_lines.tsv 列索引映射到三种性格原型
ARCHETYPE_COL = {"upbeat": (1, 2), "tsundere": (3, 4), "gentle": (5, 6)}


def pick_archetype(persona):
    """根据角色性格关键词匹配最贴近的说话风格模板。"""
    p = (persona or "").strip()
    if re.search(r"傲娇|毒舌|俏皮|高冷|怕生|腹黑|捉弄|哼", p):
        return "tsundere"
    if re.search(r"温柔|文静|冷静|安静|治愈|三无|淡然|寡言|体贴|优雅", p):
        return "gentle"
    return "upbeat"


def load_greeting_templates(archetype="upbeat"):
    """直接复用工作台/studio/greeting_lines.tsv 中的 22 条开场、告别、季节、天气、节日模板。"""
    jp_col, zh_col = ARCHETYPE_COL.get(archetype, (1, 2))
    rows = []
    for raw in GREETING_TSV.read_text("utf-8-sig").splitlines():
        cols = raw.split("\t")
        if len(cols) >= 7:
            rows.append(dict(cue=cols[0].strip(), japanese=cols[jp_col].strip(), text=cols[zh_col].strip()))
    return rows


def _rewrite_with_api(name, work, persona, user_title, base_greetings, base_core):
    """当接入外部大模型 API 时，在强制 ML 底层系统提示词约束下按人设与称呼改写问候台词。"""
    zh_title, jp_title = infer_user_title(name, work, persona, user_title)
    sys_prompt = build_ml_system_prompt(name, work, persona, zh_title)
    sample_cues = [dict(cue=g["cue"], text=g["text"], japanese=g["japanese"]) for g in base_greetings]
    prompt = (
        f"请改写以下开场、告别、天气与节日问候台词，统一称呼用户为「{zh_title}」（日语「{jp_title}」）。\n"
        "要求：保留每条 cue 键名与核心主旨不变，台词贴合角色人设并展现对用户的专属喜爱，简短口语化。\n"
        f"参考模板：{json.dumps(sample_cues, ensure_ascii=False)}\n"
        "严格返回 JSON 数组，每项含 cue, text(简体中文), japanese(自然日语)，不要输出其他说明。"
    )
    raw = online.request_text(prompt, task="dialogue", system=sys_prompt).strip()
    s, e = raw.find("["), raw.rfind("]")
    if s >= 0 and e > s:
        items = json.loads(raw[s:e + 1])
        by_cue = {str(x.get("cue", "")).strip(): x for x in items if isinstance(x, dict)}
        merged = []
        for g in base_greetings:
            hit = by_cue.get(g["cue"])
            if hit and str(hit.get("text", "")).strip() and str(hit.get("japanese", "")).strip():
                merged.append(dict(cue=g["cue"], text=str(hit["text"]).strip(), japanese=str(hit["japanese"]).strip()))
            else:
                merged.append(g)
        return merged, base_core, "online-api"
    return base_greetings, base_core, "local-template"


def _write_wav_for_line(wav_path, japanese, subtitle, scene, voice_ref="", ref_text="", role="", freq=520.0):
    """有参考音频时用本地语音合成，无参考音频时生成清晰可播的短提示音。"""
    if voice_ref and Path(voice_ref).is_file():
        import subprocess
        py = lib.PYTHON
        subprocess.run(
            [str(py), str(lib.STUDIO / "qwen_voice.py"), str(Path(voice_ref).resolve()), japanese, str(wav_path), scene, subtitle, ref_text, ""],
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return "AI合成 · 基础模板"
    pipeline._make_placeholder_wav(wav_path, freq=freq, seconds=1.2)
    return "基础模板"


def generate_base_voice_pack(role, name, persona="", voice_ref="", ref_text="", use_api=False, overwrite_greetings=True, work="", user_title=""):
    """在当前产品的独立素材库内生成强制 ML 专属向基础日常台词 + 22 条开场/告别/节日问候包。"""
    role = lib.role_id(role)
    archetype = pick_archetype(persona)
    zh_title, jp_title = infer_user_title(name, work, persona, user_title)
    call = "" if zh_title == "你" else (zh_title + "，")
    call_jp = "" if jp_title == "あなた" else (jp_title + "、")
    greetings = load_greeting_templates(archetype)
    # 若称呼不是默认的“你”，在开场/告别问候句首自然加上专属称呼
    if call:
        for g in greetings:
            if not g["text"].startswith(zh_title):
                g["text"] = call + g["text"]
            if not g["japanese"].startswith(jp_title):
                g["japanese"] = call_jp + g["japanese"]
    core_lines = [
        dict(
            scene=sc,
            text=zh.format(name=name, title=zh_title, call=call),
            japanese=jp.format(name=name, title_jp=jp_title, call_jp=call_jp),
            emotion=em,
        )
        for sc, zh, jp, em in CORE_ARCHETYPES[archetype]
    ]

    text_source = "local-template"
    if use_api and online.status().get("enabled"):
        greetings, core_lines, text_source = _rewrite_with_api(name, work, persona, zh_title, greetings, core_lines)

    # 1. 写入当前产品独立的日常基础互动台词（标记 isBase=True，不计入付费额外定制额度）
    added_core = 0
    with tempfile.TemporaryDirectory() as td:
        for idx, item in enumerate(core_lines):
            wav_path = Path(td) / f"core-{idx}.wav"
            origin = _write_wav_for_line(
                wav_path, item["japanese"], item["text"], item["scene"],
                voice_ref=voice_ref, ref_text=ref_text, role=role, freq=500.0 + idx * 28.0,
            )
            line = lib.add_voice(
                role, wav_path, item["text"], scene=item["scene"], japanese=item["japanese"],
                origin=origin, reference=str(voice_ref or ""), emotions=[item["emotion"]],
            )
            # 补充基础模板标记
            with lib.lock():
                d = lib.draft(role)
                for l in d["lines"]:
                    if l["id"] == line["id"]:
                        l["isBase"] = True
                lib.write(lib.draft_file(role), d)
            added_core += 1

    # 2. 写入当前产品独立的 22 条开场/告别/季节/天气/节日问候包（Greetings.cs 自动读取）
    greet_dir = lib.ROOT / "日语原声" / "开场与告别"
    greet_dir.mkdir(parents=True, exist_ok=True)
    index_file = greet_dir / "lines.json"
    bank = lib.read(index_file) if index_file.is_file() else {}
    role_bank = {} if overwrite_greetings else dict(bank.get(role, {}))

    for idx, g in enumerate(greetings):
        cue = g["cue"]
        if not overwrite_greetings and cue in role_bank:
            continue
        wav_name = f"{role}-{cue}-base.wav"
        wav_path = greet_dir / wav_name
        _write_wav_for_line(
            wav_path, g["japanese"], g["text"], "startup",
            voice_ref=voice_ref, ref_text=ref_text, role=role, freq=540.0 + (idx % 8) * 32.0,
        )
        with wave.open(str(wav_path)) as wf:
            secs = round(wf.getnframes() / wf.getframerate(), 2)
        planned = emo.plan(g["japanese"], "startup", g["text"])
        role_bank[cue] = dict(
            id=f"{role}.{cue}",
            text=g["text"],
            japanese=g["japanese"],
            audio=f"日语原声/开场与告别/{wav_name}",
            seconds=secs,
            emotions=sorted({lbl for _, lbl in planned}),
            isBase=True,
            archetype=archetype,
        )

    bank[role] = role_bank
    lib.write(index_file, bank)

    return dict(
        archetype=archetype,
        userTitle=zh_title,
        textSource=text_source,
        coreCount=added_core,
        greetingCount=len(role_bank),
        greetingIndex=str(index_file),
    )
