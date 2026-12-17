"""AI 主题与聊天气泡定制引擎：根据用户描述与角色人设生成协调的主题配色与气泡样式。"""
import json
import re

import online

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

# 语义风格调色盘（关键词正则, 主题名, 配色字典）
STYLE_PALETTES = [
    (
        r"赛博|霓虹|科技|未来|机甲|电竞",
        "赛博霓虹",
        dict(accent="#00B4D8", accent2="#9B5DE5", grad1="#14182B", grad2="#1B223C", grad3="#24193E",
             bubbleBg="#161C30", bubbleBorder="#00D4FF", text="#EAF6FF",
             bubbleRadius=8, bubbleBorderWidth=1.6, bubbleOpacity=0.90, bubbleFontSize=13, bubbleShadow=True),
    ),
    (
        r"暗黑|黑夜|星空|夜空|深邃|深色|夜景|星河",
        "深邃星夜",
        dict(accent="#6C8CFF", accent2="#A06CD5", grad1="#1A1F36", grad2="#232946", grad3="#2B2145",
             bubbleBg="#1F2540", bubbleBorder="#7B93E8", text="#EEF2FF",
             bubbleRadius=14, bubbleBorderWidth=1.3, bubbleOpacity=0.90, bubbleFontSize=13, bubbleShadow=True),
    ),
    (
        r"哥特|红黑|暗红|吸血鬼|玫瑰黑|狂三",
        "绯夜哥特",
        dict(accent="#C92A49", accent2="#6E1E3A", grad1="#24141D", grad2="#2E1824", grad3="#1D1626",
             bubbleBg="#281620", bubbleBorder="#D94862", text="#FFE8EE",
             bubbleRadius=10, bubbleBorderWidth=1.5, bubbleOpacity=0.92, bubbleFontSize=13, bubbleShadow=True),
    ),
    (
        r"奶油|奶茶|拿铁|焦糖|咖啡|温暖|暖白|米白|布丁",
        "温柔奶油",
        dict(accent="#B56E4B", accent2="#D49463", grad1="#FFF5E9", grad2="#FBF0E4", grad3="#F5E6D8",
             bubbleBg="#FFFBF6", bubbleBorder="#DFC0A3", text="#5A3D2E",
             bubbleRadius=16, bubbleBorderWidth=1.2, bubbleOpacity=0.96, bubbleFontSize=13, bubbleShadow=True),
    ),
    (
        r"抹茶|薄荷|森林|森绿|青草|清新|翡翠|绿",
        "清风抹茶",
        dict(accent="#2C8C68", accent2="#4FA385", grad1="#E5F7EE", grad2="#F0FAF5", grad3="#E3F2F0",
             bubbleBg="#F6FCF9", bubbleBorder="#A7D8C4", text="#1E4D3B",
             bubbleRadius=15, bubbleBorderWidth=1.2, bubbleOpacity=0.95, bubbleFontSize=13, bubbleShadow=True),
    ),
    (
        r"海盐|冰蓝|蔚蓝|天空|晴空|蓝|水色|人鱼|清凉",
        "海盐晴空",
        dict(accent="#2B7CC9", accent2="#569AE6", grad1="#E3F2FF", grad2="#EEF7FF", grad3="#E3ECFF",
             bubbleBg="#F6FBFF", bubbleBorder="#A6CCF0", text="#214468",
             bubbleRadius=15, bubbleBorderWidth=1.2, bubbleOpacity=0.94, bubbleFontSize=13, bubbleShadow=True),
    ),
    (
        r"紫罗兰|薰衣草|梦幻紫|淡紫|紫|星梦",
        "薰衣草梦境",
        dict(accent="#7D4BC4", accent2="#AD5EB8", grad1="#F1E7FF", grad2="#F7F0FF", grad3="#EAE9FF",
             bubbleBg="#FBF8FF", bubbleBorder="#CEBAE9", text="#3F2863",
             bubbleRadius=16, bubbleBorderWidth=1.2, bubbleOpacity=0.95, bubbleFontSize=13, bubbleShadow=True),
    ),
    (
        r"银白|月白|雪|霜|冷淡|极简|纯白|白",
        "月白银霜",
        dict(accent="#566988", accent2="#7C8EA8", grad1="#F1F4FA", grad2="#F7F8FC", grad3="#EAEFF7",
             bubbleBg="#FAFBFD", bubbleBorder="#C5D0E0", text="#2E3C50",
             bubbleRadius=12, bubbleBorderWidth=1.0, bubbleOpacity=0.95, bubbleFontSize=13, bubbleShadow=True),
    ),
    (
        r"落日|琥珀|暖橘|橘|橙|夕阳|活力|火焰|红",
        "落日琥珀",
        dict(accent="#D15830", accent2="#E38B29", grad1="#FFF0E3", grad2="#FFF6EE", grad3="#FDE9E2",
             bubbleBg="#FFF9F5", bubbleBorder="#E8BFA9", text="#5E3022",
             bubbleRadius=15, bubbleBorderWidth=1.2, bubbleOpacity=0.96, bubbleFontSize=13, bubbleShadow=True),
    ),
    (
        r"柠檬|向日葵|明黄|鹅黄|蜜糖|黄",
        "蜜糖柠檬",
        dict(accent="#C98A1A", accent2="#E2AD3B", grad1="#FFF9DE", grad2="#FFFCEB", grad3="#FFF2D6",
             bubbleBg="#FFFDF4", bubbleBorder="#E8D28C", text="#5A4319",
             bubbleRadius=16, bubbleBorderWidth=1.2, bubbleOpacity=0.96, bubbleFontSize=13, bubbleShadow=True),
    ),
    (
        r"樱|粉|桃|甜|少女|草莓|玫瑰|可爱",
        "樱粉星光",
        dict(accent="#C83A77", accent2="#9752B2", grad1="#FFE5EF", grad2="#F6ECFA", grad3="#E9E5FF",
             bubbleBg="#FFF8FB", bubbleBorder="#DEABC2", text="#5E354E",
             bubbleRadius=16, bubbleBorderWidth=1.2, bubbleOpacity=0.96, bubbleFontSize=13, bubbleShadow=True),
    ),
]


def _hex_to_rgb(code):
    h = code.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _luminance(code):
    r, g, b = _hex_to_rgb(code)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0


def _clean_hex(value, fallback):
    s = str(value or "").strip()
    if HEX_RE.match(s):
        return s.upper()
    return fallback


def sanitize_theme(raw, fallback_label="自定义主题"):
    """清洗并校验主题与聊天气泡配置，保证配色合法且气泡文字具备清晰可读对比度。"""
    base = dict(
        id="custom",
        label=str(raw.get("label") or fallback_label).strip()[:24] or fallback_label,
        accent="#C83A77",
        accent2="#9752B2",
        grad1="#FFE5EF",
        grad2="#F6ECFA",
        grad3="#E9E5FF",
        bubbleBg="#FFF8FB",
        bubbleBorder="#DEABC2",
        text="#5E354E",
        bubbleRadius=14.0,
        bubbleBorderWidth=1.2,
        bubbleOpacity=0.95,
        bubbleFontSize=13.0,
        bubbleShadow=True,
    )
    if str(raw.get("id") or "").strip():
        base["id"] = str(raw["id"]).strip()[:24]
    for key in ("accent", "accent2", "grad1", "grad2", "grad3", "bubbleBg", "bubbleBorder", "text"):
        base[key] = _clean_hex(raw.get(key), base[key])

    # 自动确保气泡文字色与背景色有足够对比度，防止浅底浅字或深底深字
    bg_lum = _luminance(base["bubbleBg"])
    tx_lum = _luminance(base["text"])
    if abs(bg_lum - tx_lum) < 0.34:
        base["text"] = "#2C2238" if bg_lum >= 0.5 else "#F5F2FA"

    def _num(key, lo, hi, default):
        try:
            v = float(raw.get(key, default))
        except (TypeError, ValueError):
            v = default
        return round(max(lo, min(hi, v)), 2)

    base["bubbleRadius"] = _num("bubbleRadius", 2.0, 24.0, 14.0)
    base["bubbleBorderWidth"] = _num("bubbleBorderWidth", 0.0, 4.0, 1.2)
    base["bubbleOpacity"] = _num("bubbleOpacity", 0.45, 1.0, 0.95)
    base["bubbleFontSize"] = _num("bubbleFontSize", 11.0, 18.0, 13.0)
    base["bubbleShadow"] = bool(raw.get("bubbleShadow", True))
    return base


def _design_local(requirement, name="", persona=""):
    req = (requirement or "").strip()
    combined = f"{req} {name} {persona}"
    chosen_label = "定制星光"
    chosen = dict(STYLE_PALETTES[-1][2])
    for pattern, label, pal in STYLE_PALETTES:
        if re.search(pattern, combined, re.I):
            chosen_label = label
            chosen = dict(pal)
            break

    # 识别气泡形态与质感修饰词
    if re.search(r"方角|直角|硬朗|像素|锋利", req):
        chosen["bubbleRadius"] = 5.0
    elif re.search(r"胶囊|超大圆角|很圆|圆润|Q弹|可爱", req):
        chosen["bubbleRadius"] = 20.0
    elif re.search(r"大圆角", req):
        chosen["bubbleRadius"] = 18.0

    if re.search(r"高透明|很透明|轻透|玻璃|通透", req):
        chosen["bubbleOpacity"] = 0.78
    elif re.search(r"半透明|磨砂|微透", req):
        chosen["bubbleOpacity"] = 0.85
    elif re.search(r"不透明|实心|纯色实体", req):
        chosen["bubbleOpacity"] = 1.0

    if re.search(r"无边框|去边框|不要边框", req):
        chosen["bubbleBorderWidth"] = 0.0
    elif re.search(r"粗边框|明显边框|描边", req):
        chosen["bubbleBorderWidth"] = 2.2

    if re.search(r"大字|字体大|字号大|清晰大", req):
        chosen["bubbleFontSize"] = 15.0
    elif re.search(r"小字|精致小|字号小", req):
        chosen["bubbleFontSize"] = 11.5

    if re.search(r"无阴影|不要阴影|扁平", req):
        chosen["bubbleShadow"] = False

    if req:
        short = re.sub(r"[\s，。、；！？,.!?;]+", "", req)[:8]
        chosen_label = short or chosen_label

    chosen["id"] = "custom"
    chosen["label"] = chosen_label
    return sanitize_theme(chosen, fallback_label=chosen_label)


def design_theme(requirement, name="", persona="", use_api=False):
    """根据用户需求描述（结合角色人设）AI 定制完整主题与聊天气泡方案。"""
    req = (requirement or "").strip()
    if not req:
        raise ValueError("请输入想要的主题或聊天气泡风格描述，例如：温柔奶油白配樱花粉边框、大圆角半透明气泡")

    st = online.status()
    if use_api and st["enabled"] and st["configured"] and st["key_present"]:
        prompt = (
            f"请为桌面宠物角色「{name or '桌宠'}」（人设：{persona or '温柔可爱'}）设计一套美观协调的 UI 主题与聊天气泡样式。\n"
            f"用户需求：「{req}」。\n"
            "请严格只返回一个 JSON 对象，字段如下：\n"
            "{\n"
            '  "label": "4~8字中文主题名",\n'
            '  "accent": "#RRGGBB 主强调色",\n'
            '  "accent2": "#RRGGBB 次强调色",\n'
            '  "grad1": "#RRGGBB 侧栏渐变起色",\n'
            '  "grad2": "#RRGGBB 侧栏渐变中色",\n'
            '  "grad3": "#RRGGBB 侧栏渐变终色",\n'
            '  "bubbleBg": "#RRGGBB 聊天气泡背景色",\n'
            '  "bubbleBorder": "#RRGGBB 聊天气泡边框色",\n'
            '  "text": "#RRGGBB 气泡与界面文字色（须与 bubbleBg 高对比易读）",\n'
            '  "bubbleRadius": 2到24之间的数字,\n'
            '  "bubbleBorderWidth": 0到4之间的数字,\n'
            '  "bubbleOpacity": 0.45到1.0之间的数字,\n'
            '  "bubbleFontSize": 11到18之间的数字,\n'
            '  "bubbleShadow": true或false\n'
            "}\n不要输出任何额外解释。"
        )
        raw_text = online.request_text(prompt, task="dialogue").strip()
        s, e = raw_text.find("{"), raw_text.rfind("}")
        if s >= 0 and e > s:
            parsed = json.loads(raw_text[s:e + 1])
            parsed["id"] = "custom"
            return dict(theme=sanitize_theme(parsed), provider="online-api")

    return dict(theme=_design_local(req, name=name, persona=persona), provider="local-theme-designer")
