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

# 三套日常基础互动模板（与 greeting_lines.tsv 的三类性格原型保持一致）
CORE_ARCHETYPES = {
    "upbeat": [
        ("startup", "你好呀，我是{name}，今天也一起加油吧！", "こんにちは、{name}だよ！今日も一緒に頑張ろうね！", "元气开心"),
        ("tap", "嘿嘿，点我是想一起玩吗？", "えへへ、私と遊びたいの？", "元气开心"),
        ("tap", "有什么需要帮忙的尽管告诉我哦！", "何か手伝うことがあったら何でも言ってね！", "元气鼓励"),
        ("tap", "今天也要保持好心情呀！", "今日も元気いっぱいでいこうね！", "轻快日常"),
        ("morning", "早上好！新的一天充满活力！", "おはよう！今日も元気に出発しよう！", "元气开心"),
        ("noon", "中午啦，记得按时吃午饭休息一下哦。", "お昼だよ、ちゃんとご飯を食べて休んでね。", "轻快日常"),
        ("evening", "晚上好，今天辛苦啦！", "こんばんは、今日もお疲れさま！", "含笑温柔"),
        ("goodnight", "晚安，祝你做个甜甜的好梦哦。", "おやすみ、いい夢を見てね。", "困倦"),
        ("birthday", "生日快乐！愿你每天都开开心心的！", "お誕生日おめでとう！素敵な一年になりますように！", "元气开心"),
        ("focus_start", "专注时间开始，我会在旁边陪着你哦！", "集中タイム開始だよ、そばで応援してるね！", "元气鼓励"),
        ("break", "辛苦啦，起来伸个懒腰休息一会儿吧。", "お疲れさま、少し伸びをして休もうよ。", "含笑温柔"),
    ],
    "tsundere": [
        ("startup", "哼，我是{name}，既然来了就好好陪我吧。", "ふふん、{name}よ。せっかく来たんだから相手しなさいよね。", "轻快日常"),
        ("tap", "干嘛老点我呀……真拿你没办法。", "もう、そんなに突かないでよ……仕方ないわね。", "含笑害羞"),
        ("tap", "别误会，我只是顺便陪你一会儿而已。", "勘違いしないでよね、ついでに付き合ってあげてるだけだから。", "轻快日常"),
        ("tap", "有事就直说嘛，我听着呢。", "用があるならはっきり言いなさいよ、聞いてあげるから。", "灵动好奇"),
        ("morning", "早呀，该不会刚睡醒迷糊着吧？", "おはよう、まさかまだ寝ぼけてないでしょうね？", "轻快日常"),
        ("noon", "到午饭时间了，可别忙得忘记吃饭。", "もうお昼よ、忙しいからってご飯を抜いちゃダメだからね。", "温柔"),
        ("evening", "晚上好，今天也算努力过了吧。", "こんばんは、今日もよく頑張ったんじゃない。", "含笑温柔"),
        ("goodnight", "晚安，不许偷偷熬夜哦。", "おやすみ、夜更かしは禁止よ。", "困倦"),
        ("birthday", "生日快乐啦！今天的礼物可别忘了收好。", "お誕生日おめでとう！今日くらい特別に祝ってあげるわ。", "开心"),
        ("focus_start", "要专注就拿出干劲来，我会盯着你的。", "集中するなら本気を出しなさいよ、ちゃんと見てるから。", "鼓励"),
        ("break", "差不多该歇会儿了，别把身体累坏了。", "そろそろ休憩しなさいよ、無理は禁物だからね。", "温柔"),
    ],
    "gentle": [
        ("startup", "你好，我是{name}，今天也请多关照。", "こんにちは、{name}です。今日もよろしくお願いします。", "含笑温柔"),
        ("tap", "嗯？我在呢，有什么想聊的吗？", "ん？ここにいるよ、何か話したいことがあるの？", "温柔"),
        ("tap", "和你待在一起的时候，感觉很安心。", "一緒にいると、なんだか安心するね。", "含笑温柔"),
        ("tap", "累了的话，随时可以靠着休息一会儿。", "疲れたときは、いつでも少し休んでいいんだよ。", "温柔"),
        ("morning", "早安，希望今天也是平静美好的一天。", "おはよう、今日も穏やかで素敵な一日になりますように。", "含笑温柔"),
        ("noon", "中午好，记得好好吃饭、补充水分。", "こんにちは、お昼ご飯をゆっくり食べてね。", "温柔"),
        ("evening", "晚上好，辛苦一天了，放松一下吧。", "こんばんは、今日もお疲れさま。ゆっくりしてね。", "温柔"),
        ("goodnight", "晚安，愿你今晚睡得安稳香甜。", "おやすみなさい、ゆっくり休んでね。", "困倦"),
        ("birthday", "生日快乐，能陪你度过这一天很开心。", "お誕生日おめでとう、今日を一緒に祝えて嬉しいよ。", "含笑温柔"),
        ("focus_start", "开始专注吧，我会安静地陪在你身边。", "集中しようね、静かにそばで見守っているよ。", "温柔"),
        ("break", "先休息一下眼睛和肩膀吧，辛苦了。", "少し目と肩を休めてね、お疲れさま。", "温柔"),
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


def _rewrite_with_api(name, persona, base_greetings, base_core):
    """当接入外部大模型 API 时，在保持每条主旨一致的前提下按角色人设微调语气差异。"""
    sample_cues = [dict(cue=g["cue"], text=g["text"], japanese=g["japanese"]) for g in base_greetings]
    prompt = (
        f"请为桌宠角色「{name}」（性格：{persona or '自然亲切'}）改写以下开场、告别、天气与节日问候台词。\n"
        "要求：保留每条 cue 键名与核心主旨不变，但台词 wording 贴合角色人设并有自然差异，简短口语化。\n"
        f"参考模板：{json.dumps(sample_cues, ensure_ascii=False)}\n"
        "严格返回 JSON 数组，每项含 cue, text(简体中文), japanese(自然日语)，不要输出其他说明。"
    )
    raw = online.request_text(prompt, task="dialogue").strip()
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


def generate_base_voice_pack(role, name, persona="", voice_ref="", ref_text="", use_api=False, overwrite_greetings=True):
    """在当前产品的独立素材库内生成标准基础日常台词 + 22 条开场/告别/节日问候包。"""
    role = lib.role_id(role)
    archetype = pick_archetype(persona)
    greetings = load_greeting_templates(archetype)
    core_lines = [
        dict(scene=sc, text=zh.format(name=name), japanese=jp.format(name=name), emotion=em)
        for sc, zh, jp, em in CORE_ARCHETYPES[archetype]
    ]

    text_source = "local-template"
    if use_api and online.status().get("enabled"):
        greetings, core_lines, text_source = _rewrite_with_api(name, persona, greetings, core_lines)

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
        textSource=text_source,
        coreCount=added_core,
        greetingCount=len(role_bank),
        greetingIndex=str(index_file),
    )
