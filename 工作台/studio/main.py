"""星光工房 · 自定义桌宠制作工作台（默认免注册免费版 + VIP 版增强）"""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import emotion as emo
import library as lib
import motion_designer
import motion_editor
import online
import pipeline
import planner
import providers as api

PALETTE = {
    "bg": "#FAF7FA",
    "surface": "#FFFFFF",
    "surface_alt": "#F4ECF3",
    "border": "#E5D7E3",
    "text": "#2D2133",
    "muted": "#7A6B82",
    "primary": "#D95B96",
    "primary_hover": "#C24680",
    "free_bg": "#E6F7EF",
    "free_fg": "#1D7A52",
    "vip": "#E5941F",
    "vip_hover": "#CC7F12",
    "vip_bg": "#FFF6E5",
    "vip_fg": "#9A5B06",
    "ok_bg": "#E6F7EF",
    "ok_fg": "#1D7A52",
    "warn_bg": "#FFF6E5",
    "warn_fg": "#9A5B06",
}

FONT_BASE = ("Microsoft YaHei UI", 10)
FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")
FONT_TITLE = ("Microsoft YaHei UI", 14, "bold")
FONT_SUB = ("Microsoft YaHei UI", 9)
FONT_SECTION = ("Microsoft YaHei UI", 11, "bold")

SCENE_LABELS = [
    ("startup", "开场问候"),
    ("tap", "点击互动"),
    ("morning", "早安问候"),
    ("noon", "午安问候"),
    ("evening", "晚间问候"),
    ("goodnight", "晚安告别"),
    ("birthday", "生日祝福"),
    ("focus_start", "专注开始"),
    ("focus_end", "专注结束"),
    ("break", "休息提醒"),
    ("custom", "日常自定义"),
]
SCENE_ID_TO_ZH = dict(SCENE_LABELS)
SCENE_ZH_TO_ID = {zh: sid for sid, zh in SCENE_LABELS}


def _enable_high_dpi():
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def _make_role_id(name, fallback="pet"):
    ascii_part = re.sub(r"[^a-zA-Z0-9]+", "_", (name or "")).strip("_").lower()
    if ascii_part and ascii_part[0].isalpha():
        return ascii_part[:24]
    if (name or "").strip():
        return "pet_" + hashlib.sha1(name.strip().encode("utf8")).hexdigest()[:8]
    return fallback


class ScrollableFrame(ttk.Frame):
    """Scrollable container so High-DPI Windows never clips form fields or hints."""

    def __init__(self, parent, bg=PALETTE["surface"]):
        super().__init__(parent, style="Card.TFrame")
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, borderwidth=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas, style="Inner.TFrame", padding=(18, 16))
        self._win_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self.inner.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win_id, width=e.width))
        self.canvas.bind("<Enter>", lambda _: self.canvas.bind_all("<MouseWheel>", self._on_wheel))
        self.canvas.bind("<Leave>", lambda _: self.canvas.unbind_all("<MouseWheel>"))

    def _on_wheel(self, event):
        if self.canvas.winfo_exists():
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


def _configure_styles(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    bg = PALETTE["bg"]
    surface = PALETTE["surface"]
    border = PALETTE["border"]
    text = PALETTE["text"]
    muted = PALETTE["muted"]

    root.configure(bg=bg)
    root.option_add("*Font", FONT_BASE)

    style.configure(".", background=bg, foreground=text, font=FONT_BASE)
    style.configure("TFrame", background=bg)
    style.configure("Card.TFrame", background=surface, relief="solid", borderwidth=1)
    style.configure("Inner.TFrame", background=surface)
    style.configure("TLabel", background=bg, foreground=text, font=FONT_BASE)
    style.configure("Card.TLabel", background=surface, foreground=text, font=FONT_BASE)
    style.configure("Muted.TLabel", background=bg, foreground=muted, font=FONT_SUB)
    style.configure("CardMuted.TLabel", background=surface, foreground=muted, font=FONT_SUB)
    style.configure("Section.TLabel", background=surface, foreground=text, font=FONT_SECTION)
    style.configure("Brand.TLabel", background=bg, foreground=text, font=FONT_TITLE)

    style.configure(
        "TButton",
        background=surface,
        foreground=text,
        bordercolor=border,
        lightcolor=surface,
        darkcolor=surface,
        padding=(12, 6),
        relief="solid",
        borderwidth=1,
    )
    style.map(
        "TButton",
        background=[("active", PALETTE["surface_alt"]), ("pressed", "#EEDDE9")],
        bordercolor=[("active", PALETTE["primary"])],
    )

    style.configure(
        "Primary.TButton",
        background=PALETTE["primary"],
        foreground="#FFFFFF",
        bordercolor=PALETTE["primary"],
        lightcolor=PALETTE["primary"],
        darkcolor=PALETTE["primary"],
        padding=(16, 8),
        font=FONT_BOLD,
        relief="flat",
    )
    style.map("Primary.TButton", background=[("active", PALETTE["primary_hover"]), ("disabled", "#E2B5CA")])

    style.configure(
        "Vip.TButton",
        background=PALETTE["vip"],
        foreground="#FFFFFF",
        bordercolor=PALETTE["vip"],
        lightcolor=PALETTE["vip"],
        darkcolor=PALETTE["vip"],
        padding=(14, 6),
        font=FONT_BOLD,
        relief="flat",
    )
    style.map("Vip.TButton", background=[("active", PALETTE["vip_hover"]), ("pressed", "#B56E0C")])

    style.configure("TEntry", fieldbackground="#FFFFFF", foreground=text, bordercolor=border, padding=(8, 6))
    style.map("TEntry", bordercolor=[("focus", PALETTE["primary"])])
    style.configure("TCombobox", fieldbackground="#FFFFFF", background=surface, foreground=text, bordercolor=border, padding=(6, 5))
    style.map("TCombobox", bordercolor=[("focus", PALETTE["primary"])])
    style.configure("Card.TRadiobutton", background=surface, foreground=text, font=FONT_BASE)
    style.configure("Card.TCheckbutton", background=surface, foreground=text, font=FONT_BASE)

    style.configure("TNotebook", background=bg, borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", background=PALETTE["surface_alt"], foreground=muted, padding=(20, 10), font=FONT_BOLD, borderwidth=0)
    style.map("TNotebook.Tab", background=[("selected", surface), ("active", "#EFE4EE")], foreground=[("selected", PALETTE["primary"]), ("active", text)])
    style.configure("Starlight.Horizontal.TProgressbar", troughcolor=PALETTE["surface_alt"], background=PALETTE["primary"], thickness=5)


class Studio:
    def __init__(self, root):
        self.root = root
        _configure_styles(root)
        root.title("星光工房 · 自定义桌宠工作台 · " + lib.BASE.name)
        root.geometry("1040x780")
        root.minsize(900, 660)

        self.busy = False
        self.status = tk.StringVar(value="免费版已就绪 · 无需注册，支持搜角色名与 IP，请上传参考图与音源")

        published = lib.read(lib.PACKS / "active.json")
        roles = list(published)
        for path in sorted(lib.DRAFTS.glob("*.json")):
            if path.name.endswith((".plan.json", ".workflow.json", ".reviews.json", ".采集.json")):
                continue
            data = lib.read(path)
            if path.stem not in roles and isinstance(data, dict) and data.get("id") == path.stem:
                roles.append(path.stem)

        self.role = tk.StringVar(value=next(iter(roles), "pet"))
        self.roles = roles or ["pet"]

        # Character tab (only Name + Custom Persona!)
        self.char_name = tk.StringVar()
        self.char_persona = tk.StringVar()
        self.char_ip_note = tk.StringVar(value="输入桌宠名字后，点击「搜索角色与 IP」自动匹配原设；性格留空则默认使用原设。")
        self.current_plan = None

        # Image tab (Upload + VIP Smart Search 1~99)
        self.img_req = tk.StringVar(value="粉色、全身 Q 版、透明背景")
        self.img_count = tk.IntVar(value=10)
        self.current_portrait_var = tk.StringVar(value="当前桌宠立绘：未选择")

        # Voice tab (Upload + VIP Search + Custom Synth + Dropdown Rating/Emotion)
        self.voice_ref = tk.StringVar()
        self.voice_search_req = tk.StringVar(value="元气日语少女原声")
        self.subtitle = tk.StringVar()
        self.japanese = tk.StringVar()
        self.scene_zh = tk.StringVar(value="点击互动")
        self.voice_emotion = tk.StringVar(value="自动判断")
        self.voice_tone_note = tk.StringVar()
        self.voice_selected_label = tk.StringVar()
        self.voice_rating = tk.IntVar(value=5)
        self.voice_review = tk.StringVar()
        self.lines = []
        self.line_label_map = {}

        # Motion tab (100% Chinese, description -> LLM/engine, max 10 special motions)
        self.motion_desc = tk.StringVar()
        self.motion_seconds = tk.StringVar(value="2.0")
        self.motion_loop = tk.BooleanVar(value=False)
        self.motion_zh_selected = tk.StringVar()
        self.motion_zh_to_id = {}
        self.motion = tk.StringVar(value="wave")

        container = ttk.Frame(root, padding=(18, 14, 18, 12))
        container.pack(fill="both", expand=True)

        self._build_top_bar(container)

        self.tabs = ttk.Notebook(container)
        self.tabs.pack(fill="both", expand=True, pady=(12, 10))

        t1 = ScrollableFrame(self.tabs)
        t2 = ScrollableFrame(self.tabs)
        t3 = ScrollableFrame(self.tabs)
        t4 = ScrollableFrame(self.tabs)

        self.tabs.add(t1, text="① 角色与出品")
        self.tabs.add(t2, text="② 图片素材")
        self.tabs.add(t3, text="③ 台词与语音")
        self.tabs.add(t4, text="④ Live2D 动作")

        self._build_character_tab(t1.inner)
        self._build_image_tab(t2.inner)
        self._build_voice_tab(t3.inner)
        self._build_motion_tab(t4.inner)
        self._build_statusbar(container)

        self._refresh_edition_badge()
        self.load()

    def _is_vip_active(self):
        st = online.status()
        return bool(st["enabled"] and st["configured"] and st["key_present"])

    def _current_tier(self):
        return "paid" if self._is_vip_active() else "free"

    def _build_top_bar(self, parent):
        top = ttk.Frame(parent)
        top.pack(fill="x")

        left = ttk.Frame(top)
        left.pack(side="left")
        ttk.Label(left, text="✦ 星光工房", style="Brand.TLabel").pack(side="left")

        self.edition_badge = tk.Label(
            left,
            text="免费版 · 免注册",
            bg=PALETTE["free_bg"],
            fg=PALETTE["free_fg"],
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=10,
            pady=3,
        )
        self.edition_badge.pack(side="left", padx=(10, 16))

        ttk.Label(left, text="本机作品：", style="Muted.TLabel").pack(side="left")
        choices = [p.name for p in lib.PRODUCTS.iterdir() if (p / "角色包/active.json").is_file()]
        self.product_box = ttk.Combobox(left, values=choices, state="readonly", width=16)
        self.product_box.set(lib.BASE.name)
        self.product_box.pack(side="left", padx=(4, 6))
        self.product_box.bind("<<ComboboxSelected>>", lambda _: self.open_product(self.product_box.get()))
        ttk.Button(left, text="+ 新建作品", command=lambda: self.guard(self.new_product)).pack(side="left", padx=(0, 6))
        ttk.Button(left, text="打开目录", command=lambda: os.startfile(lib.BASE)).pack(side="left")

        right = ttk.Frame(top)
        right.pack(side="right")
        ttk.Button(right, text="▶ 一键启动桌宠", style="Primary.TButton", command=lambda: self.guard(self.launch)).pack(side="left", padx=(0, 8))
        ttk.Button(right, text="✦ VIP 版", style="Vip.TButton", command=lambda: self.guard(self.open_vip_modal)).pack(side="left")

    def _section_card(self, parent, title, subtitle=""):
        card = tk.Frame(parent, bg=PALETTE["bg"], highlightbackground=PALETTE["border"], highlightthickness=1, padx=16, pady=14)
        card.pack(fill="x", pady=(0, 14))
        tk.Label(card, text=title, bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_SECTION).pack(anchor="w")
        if subtitle:
            tk.Label(card, text=subtitle, bg=PALETTE["bg"], fg=PALETTE["muted"], font=FONT_SUB, wraplength=880, justify="left").pack(anchor="w", pady=(3, 10))
        return card

    def _build_character_tab(self, parent):
        # If flagship 魔伊, allow switching among its exclusive 3 roles
        if lib.is_team_enabled():
            team_bar = tk.Frame(parent, bg=PALETTE["vip_bg"], highlightbackground=PALETTE["vip"], highlightthickness=1, padx=14, pady=8)
            team_bar.pack(fill="x", pady=(0, 14))
            tk.Label(team_bar, text="✦ 「魔伊」专用三人组队作品 · 切换角色：", bg=PALETTE["vip_bg"], fg=PALETTE["vip_fg"], font=FONT_BOLD).pack(side="left")
            role_labels = {"illya": "伊莉雅", "kuro": "小黑", "miyu": "美游"}
            self.team_role_map = {role_labels.get(r, r): r for r in self.roles}
            self.team_box = ttk.Combobox(team_bar, values=list(self.team_role_map.keys()), state="readonly", width=12)
            self.team_box.set(role_labels.get(self.role.get(), self.role.get()))
            self.team_box.pack(side="left", padx=8)
            self.team_box.bind("<<ComboboxSelected>>", lambda _: self._switch_team_role())

        card = self._section_card(
            parent,
            "角色设定",
            "只需填写桌宠名字与性格（性格留空则自动搜索原设）。免费版支持搜索角色名和 IP，但图片与音源需自行上传。",
        )

        r1 = tk.Frame(card, bg=PALETTE["bg"])
        r1.pack(fill="x", pady=(0, 10))
        tk.Label(r1, text="桌宠名字（角色名字）", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BOLD, width=20, anchor="w").pack(side="left")
        ttk.Entry(r1, textvariable=self.char_name).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(r1, text="搜索角色与 IP", command=lambda: self.guard(self.search_character)).pack(side="left")

        r2 = tk.Frame(card, bg=PALETTE["bg"])
        r2.pack(fill="x", pady=(0, 8))
        tk.Label(r2, text="自定义性格（可选）", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BOLD, width=20, anchor="w").pack(side="left")
        ttk.Entry(r2, textvariable=self.char_persona).pack(side="left", fill="x", expand=True)

        tk.Label(card, textvariable=self.char_ip_note, bg=PALETTE["bg"], fg=PALETTE["muted"], font=FONT_SUB, wraplength=880, justify="left").pack(anchor="w", pady=(2, 10))

        btns = tk.Frame(card, bg=PALETTE["bg"])
        btns.pack(fill="x")
        ttk.Button(btns, text="保存角色设定", command=lambda: self.guard(self.save_character)).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="✦ 生成并发布桌宠", style="Primary.TButton", command=lambda: self.guard(self.build_and_publish)).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="▶ 一键启动桌宠", command=lambda: self.guard(self.launch)).pack(side="left")

        # Overview status card
        info = self._section_card(
            parent,
            "当前作品状态与版本说明",
            "单角色模式（多角色组队为「魔伊」专用）；每个角色除基础动作（站立、走动、挥手、坐立、躺下）外，最多可设计 10 个特殊动作。",
        )
        self.summary_label = tk.Label(info, text="", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BASE, justify="left")
        self.summary_label.pack(anchor="w")

    def _build_image_tab(self, parent):
        # 1. Local Upload (Free & VIP)
        up = self._section_card(
            parent,
            "① 上传本地图片（免费版 / VIP 通用）",
            "免费版请直接上传参考图或透明立绘；若图片带有背景，点击「一键自动抠图」即可转为透明桌宠立绘。",
        )
        tk.Label(up, textvariable=self.current_portrait_var, bg=PALETTE["bg"], fg=PALETTE["primary"], font=FONT_BOLD).pack(anchor="w", pady=(0, 8))
        ub = tk.Frame(up, bg=PALETTE["bg"])
        ub.pack(fill="x")
        ttk.Button(ub, text="上传图片", style="Primary.TButton", command=lambda: self.guard(self.upload_images)).pack(side="left", padx=(0, 8))
        ttk.Button(ub, text="设为桌宠立绘", command=lambda: self.guard(self.set_selected_portrait)).pack(side="left", padx=(0, 8))
        ttk.Button(ub, text="一键自动抠图并设为立绘", command=lambda: self.guard(self.auto_cutout_selected)).pack(side="left", padx=(0, 8))
        ttk.Button(ub, text="查看选中图片", command=lambda: self.guard(lambda: os.startfile(lib.inside(lib.ROOT, self.selected_image())))).pack(side="left")

        # 2. VIP Auto Search & Download (1 ~ 99)
        vip_card = self._section_card(
            parent,
            "② ✦ 按需求自动搜图下载（VIP 专属 · 最多 99 张）",
            "描述你想要的图片风格（如：粉色、战斗、全身 Q 版），由大模型判定筛选并自动下载到本机素材库。",
        )
        vr = tk.Frame(vip_card, bg=PALETTE["bg"])
        vr.pack(fill="x")
        tk.Label(vr, text="图片需求描述", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BASE).pack(side="left", padx=(0, 6))
        ttk.Entry(vr, textvariable=self.img_req).pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Label(vr, text="数量(1~99)", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BASE).pack(side="left", padx=(0, 4))
        ttk.Spinbox(vr, from_=1, to=99, textvariable=self.img_count, width=5).pack(side="left", padx=(0, 10))
        ttk.Button(vr, text="✦ 智能搜图下载 (VIP)", style="Vip.TButton", command=lambda: self.guard(self.vip_download_images)).pack(side="left")

        # Image list
        lst_card = self._section_card(parent, "本机已导入图片列表", "点击选中图片，可查看、自动抠图或设为当前桌宠立绘。")
        self.images = tk.Listbox(
            lst_card,
            height=9,
            exportselection=False,
            bg="#FFFFFF",
            fg=PALETTE["text"],
            selectbackground=PALETTE["primary"],
            selectforeground="#FFFFFF",
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
        )
        self.images.pack(fill="both", expand=True)

    def _build_voice_tab(self, parent):
        # 1. Upload Audio + VIP Search Audio
        src = self._section_card(
            parent,
            "① 音源获取：上传音频 / VIP 自动搜索下载",
            "免费版请上传本地音频作为参考音色或直接导入台词；VIP 版支持按文字需求联网搜索下载音源。",
        )
        r1 = tk.Frame(src, bg=PALETTE["bg"])
        r1.pack(fill="x", pady=(0, 8))
        tk.Label(r1, text="本地音频路径", bg=PALETTE["bg"], fg=PALETTE["text"], width=12, anchor="w").pack(side="left")
        ttk.Entry(r1, textvariable=self.voice_ref).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(r1, text="上传音频", style="Primary.TButton", command=self.pick_audio).pack(side="left")

        r2 = tk.Frame(src, bg=PALETTE["bg"])
        r2.pack(fill="x")
        tk.Label(r2, text="VIP 音源需求", bg=PALETTE["bg"], fg=PALETTE["text"], width=12, anchor="w").pack(side="left")
        ttk.Entry(r2, textvariable=self.voice_search_req).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(r2, text="✦ 自动搜索音源 (VIP)", style="Vip.TButton", command=lambda: self.guard(self.vip_download_audio)).pack(side="left")

        # 2. Custom Dialogue & Synthesis
        gen = self._section_card(
            parent,
            "② 自定义生成台词（使用现有本地合成）",
            "自由编写中文字幕，可自动生成日语台词，并指定情感与语气补充说明后合成语音。",
        )
        for lbl, var in [("中文字幕", self.subtitle), ("日语台词", self.japanese), ("语气补充说明", self.voice_tone_note)]:
            r = tk.Frame(gen, bg=PALETTE["bg"])
            r.pack(fill="x", pady=3)
            tk.Label(r, text=lbl, bg=PALETTE["bg"], fg=PALETTE["text"], width=12, anchor="w").pack(side="left")
            ttk.Entry(r, textvariable=var).pack(side="left", fill="x", expand=True)

        opts = tk.Frame(gen, bg=PALETTE["bg"])
        opts.pack(fill="x", pady=(8, 4))
        tk.Label(opts, text="触发场景", bg=PALETTE["bg"], fg=PALETTE["text"]).pack(side="left", padx=(0, 4))
        ttk.Combobox(opts, textvariable=self.scene_zh, values=[zh for _, zh in SCENE_LABELS], state="readonly", width=12).pack(side="left", padx=(0, 12))
        tk.Label(opts, text="情感风格", bg=PALETTE["bg"], fg=PALETTE["text"]).pack(side="left", padx=(0, 4))
        ttk.Combobox(opts, textvariable=self.voice_emotion, values=["自动判断"] + list(emo.PROFILES.keys()), state="readonly", width=12).pack(side="left", padx=(0, 12))
        ttk.Button(opts, text="中文转日语", command=lambda: self.guard(self.translate_line)).pack(side="left", padx=(0, 6))
        ttk.Button(opts, text="直接导入音频", command=lambda: self.guard(self.upload_voice_line)).pack(side="left", padx=(0, 6))
        ttk.Button(opts, text="✦ 合成台词语音", style="Primary.TButton", command=lambda: self.guard(self.synth_voice_line)).pack(side="left")

        # 3. Existing Voice Dropdown + Preview + Rating + Emotion Adjust
        rev = self._section_card(
            parent,
            "③ 已有台词试听、评价打分与情感调整",
            "下拉选择任意已有台词，试听体验后打 1～5 星并补充情感语气反馈，可保存或重新合成。",
        )
        top_rev = tk.Frame(rev, bg=PALETTE["bg"])
        top_rev.pack(fill="x", pady=(0, 8))
        tk.Label(top_rev, text="选择台词", bg=PALETTE["bg"], fg=PALETTE["text"], width=10, anchor="w").pack(side="left")
        self.voice_dropdown = ttk.Combobox(top_rev, textvariable=self.voice_selected_label, state="readonly")
        self.voice_dropdown.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.voice_dropdown.bind("<<ComboboxSelected>>", lambda _: self._on_voice_dropdown_select())
        ttk.Button(top_rev, text="▶ 试听", command=lambda: self.guard(self.preview_selected_voice)).pack(side="left")

        star_row = tk.Frame(rev, bg=PALETTE["bg"])
        star_row.pack(fill="x", pady=(0, 6))
        tk.Label(star_row, text="体验打分：", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BOLD).pack(side="left")
        for s in range(1, 6):
            ttk.Radiobutton(star_row, text=f"{s}★", variable=self.voice_rating, value=s).pack(side="left", padx=4)
        tk.Label(star_row, text="评语 / 语气建议：", bg=PALETTE["bg"], fg=PALETTE["muted"], font=FONT_SUB).pack(side="left", padx=(12, 4))
        ttk.Entry(star_row, textvariable=self.voice_review).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(star_row, text="保存评分与情感", style="Primary.TButton", command=lambda: self.guard(self.save_voice_rating)).pack(side="left")

    def _build_motion_tab(self, parent):
        # 1. Default Basic Motions (Chinese labels only)
        base_card = self._section_card(
            parent,
            "默认基础动作模板（全部角色自带）",
            "基础动作已内置平滑连续动画模板，无需手动标记或调曲线。",
        )
        pills = tk.Frame(base_card, bg=PALETTE["bg"])
        pills.pack(fill="x")
        for _, zh in motion_designer.BASIC_MOTION_LABELS:
            tk.Label(
                pills,
                text="✓ " + zh,
                bg=PALETTE["free_bg"],
                fg=PALETTE["free_fg"],
                font=FONT_BOLD,
                padx=12,
                pady=5,
            ).pack(side="left", padx=(0, 8))

        # 2. Text-described Special Motions (Max 10)
        sp = self._section_card(
            parent,
            "✦ 自定义特殊动作（用文字描述，自动生成流畅动画 · 最多 10 个）",
            "只需输入中文动作描述（如：害羞捂脸、转圈欢呼、挥舞魔杖、生气跺脚），自动生成首尾衔接的流畅动作。",
        )
        head_q = tk.Frame(sp, bg=PALETTE["bg"])
        head_q.pack(fill="x", pady=(0, 8))
        self.motion_quota_label = tk.Label(head_q, text="", bg=PALETTE["free_bg"], fg=PALETTE["free_fg"], font=FONT_BOLD, padx=10, pady=3)
        self.motion_quota_label.pack(side="left")

        r1 = tk.Frame(sp, bg=PALETTE["bg"])
        r1.pack(fill="x", pady=(0, 10))
        tk.Label(r1, text="动作文字描述", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BOLD).pack(side="left", padx=(0, 8))
        ttk.Entry(r1, textvariable=self.motion_desc).pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Label(r1, text="时长(秒)", bg=PALETTE["bg"], fg=PALETTE["text"]).pack(side="left", padx=(0, 4))
        ttk.Entry(r1, textvariable=self.motion_seconds, width=6).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(r1, text="循环", variable=self.motion_loop).pack(side="left", padx=(0, 10))
        ttk.Button(r1, text="✦ 生成流畅动作", style="Primary.TButton", command=lambda: self.guard(self.create_custom_motion)).pack(side="left")

        r2 = tk.Frame(sp, bg=PALETTE["bg"])
        r2.pack(fill="x")
        tk.Label(r2, text="当前动作列表", bg=PALETTE["bg"], fg=PALETTE["text"]).pack(side="left", padx=(0, 8))
        self.motion_box = ttk.Combobox(r2, textvariable=self.motion_zh_selected, state="readonly", width=26)
        self.motion_box.pack(side="left", padx=(0, 8))
        ttk.Button(r2, text="▶ 预览选中动作", command=lambda: self.guard(self.preview_motion)).pack(side="left", padx=(0, 8))
        ttk.Button(r2, text="删除自定义动作", command=lambda: self.guard(self.delete_custom_motion)).pack(side="left")

    def _build_statusbar(self, parent):
        bar = ttk.Frame(parent)
        bar.pack(fill="x")
        ttk.Label(bar, textvariable=self.status, style="Muted.TLabel").pack(side="left")
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=180, style="Starlight.Horizontal.TProgressbar")
        self.progress.pack(side="right")

    def _refresh_edition_badge(self):
        if self._is_vip_active():
            self.edition_badge.configure(text="✦ VIP 版 · 云端增强已启用", bg=PALETTE["vip_bg"], fg=PALETTE["vip_fg"])
        else:
            self.edition_badge.configure(text="免费版 · 免注册", bg=PALETTE["free_bg"], fg=PALETTE["free_fg"])

    def _switch_team_role(self):
        rid = self.team_role_map.get(self.team_box.get())
        if rid:
            self.role.set(rid)
            self.load()

    def _refresh_motions_ui(self):
        items = motion_designer.list_motions_zh()
        self.motion_zh_to_id = {}
        labels = []
        for m in items:
            tag = "【特殊】" if m["is_custom"] else "【默认】"
            display = f"{tag}{m['label']} ({m['seconds']}秒)"
            self.motion_zh_to_id[display] = m["id"]
            labels.append(display)
        self.motion_box.configure(values=labels)
        if labels and self.motion_zh_selected.get() not in self.motion_zh_to_id:
            self.motion_zh_selected.set(labels[0])
        used = len(motion_designer.list_custom_motions())
        limit = motion_designer.MAX_SPECIAL_MOTIONS
        full = used >= limit
        self.motion_quota_label.configure(
            text=f"特殊动作配额：{used} / {limit}",
            bg=PALETTE["warn_bg"] if full else PALETTE["free_bg"],
            fg=PALETTE["warn_fg"] if full else PALETTE["free_fg"],
        )

    def load(self):
        d = lib.draft(self.role.get())
        self.char_name.set(d.get("name", ""))
        self.char_persona.set(d.get("persona", ""))
        selected = lib.ROOT / "日语原声/已选声线/声线.json"
        entry = lib.read(selected).get(d["id"]) if selected.exists() else None
        preferred = api.preferred_gsv(d["id"])
        if preferred:
            self.voice_ref.set(str(preferred))
        elif entry:
            self.voice_ref.set(str(selected.parent / entry["sample"]))
        self.refresh()

    def refresh(self):
        d = lib.draft(self.role.get())
        self.items = lib.read(lib.INDEX)
        self.images.delete(0, tk.END)
        for r in self.items:
            self.images.insert(tk.END, Path(r["file"]).name)
        self.current_portrait_var.set("当前桌宠立绘：" + (Path(d["image"]).name if d.get("image") else "未选择（请上传图片）"))

        self.lines = d.get("lines", [])
        self.line_label_map = {}
        labels = []
        for idx, l in enumerate(self.lines):
            stars = ("★" * int(l.get("rating", 0))) if l.get("rating") else "未评分"
            emo_tag = "/".join(l.get("emotions", [])) or "日常"
            sc = SCENE_ID_TO_ZH.get(l["events"][0], l["events"][0]) if l.get("events") else "日常"
            lbl = f"{idx + 1}. [{stars}] [{sc}·{emo_tag}] {l['text'][:32]}"
            self.line_label_map[lbl] = l
            labels.append(lbl)
        self.voice_dropdown.configure(values=labels)
        if labels:
            if self.voice_selected_label.get() not in self.line_label_map:
                self.voice_selected_label.set(labels[0])
            self._on_voice_dropdown_select()
        else:
            self.voice_selected_label.set("")

        self._refresh_motions_ui()
        model_ok = "已自动绑定" if d.get("model") else "未绑定（发布时自动绑定）"
        self.summary_label.configure(
            text=(
                f"当前作品：{lib.BASE.name}    |    角色名：{d.get('name') or '未命名'}\n"
                f"立绘状态：{'已设置' if d.get('image') else '未上传'}    |    "
                f"台词数量：{len(self.lines)} 条    |    Live2D 模型：{model_ok}"
            )
        )

    def _on_voice_dropdown_select(self):
        line = self.line_label_map.get(self.voice_selected_label.get())
        if not line:
            return
        self.subtitle.set(line.get("text", ""))
        self.japanese.set(line.get("japanese", ""))
        if line.get("events"):
            self.scene_zh.set(SCENE_ID_TO_ZH.get(line["events"][0], "日常自定义"))
        self.voice_emotion.set(line["emotions"][0] if line.get("emotions") else "自动判断")
        self.voice_tone_note.set(line.get("toneNote", ""))
        self.voice_rating.set(int(line.get("rating") or 5))
        self.voice_review.set(line.get("reviewNote", ""))

    # --- Actions ---
    def search_character(self):
        name = self.char_name.get().strip()
        if not name:
            raise ValueError("请先输入桌宠名字（角色名字）")
        persona = self.char_persona.get().strip()
        tier = self._current_tier()
        holder = {}

        def job():
            holder["plan"] = planner.research_character(name, persona=persona, tier=tier, allow_fallback=True)

        def done():
            plan = holder["plan"]
            self.current_plan = plan
            if not self.char_persona.get().strip() and plan.get("persona"):
                self.char_persona.set(plan["persona"])
            self.char_ip_note.set(f"检索结果：{plan.get('match_note', '')}")
            self.status.set("已完成角色与 IP 检索，未填性格时已默认填入原设")

        self.run(job, done)

    def save_character(self):
        name = self.char_name.get().strip()
        if not name:
            raise ValueError("请填写桌宠名字")
        lib.update(self.role.get(), name=name, persona=self.char_persona.get().strip())
        self.refresh()
        self.status.set("角色设定已保存")

    def build_and_publish(self):
        name = self.char_name.get().strip()
        if not name:
            raise ValueError("请先填写桌宠名字")
        role = self.role.get()
        d = lib.draft(role)
        if not d.get("image"):
            raise ValueError("请先到「② 图片素材」上传并设置一张桌宠立绘")
        lib.update(role, name=name, persona=self.char_persona.get().strip())

        def job():
            # Auto rig if not rigged yet
            if not lib.draft(role).get("model"):
                try:
                    lib.auto_rig(role)
                except Exception:
                    pass
            # Ensure at least one voice line exists
            if not lib.draft(role).get("lines"):
                import tempfile
                with tempfile.TemporaryDirectory() as td:
                    wav = Path(td) / "startup.wav"
                    pipeline._make_placeholder_wav(wav)
                    lib.add_voice(role, wav, f"你好呀，我是{name}！", scene="startup", japanese="こんにちは！", origin="默认提示音")
            lib.publish(role)

        def done():
            self.refresh()
            messagebox.showinfo("星光工房", f"桌宠「{name}」已发布完成！\n点击顶部「▶ 一键启动桌宠」即可体验。")

        self.run(job, done)

    def selected_image(self):
        sel = self.images.curselection()
        if not sel:
            raise ValueError("请先在下方列表选中一张图片")
        return self.items[sel[0]]["file"]

    def upload_images(self):
        files = filedialog.askopenfilenames(filetypes=[("图片", "*.png *.jpg *.jpeg *.webp *.bmp")])
        if not files:
            return
        name = self.char_name.get().strip() or self.role.get()
        role = self.role.get()
        holder = []

        def job():
            for f in files:
                holder.append(lib.import_picture(Path(f), [name]))
            if holder and not lib.draft(role).get("image"):
                lib.update(role, image=holder[0])

        self.run(job, self.refresh)

    def set_selected_portrait(self):
        lib.update(self.role.get(), image=self.selected_image(), model="")
        self.refresh()
        self.status.set("已设为当前桌宠立绘")

    def auto_cutout_selected(self):
        role = self.role.get()
        img = self.selected_image()

        def job():
            out = lib.extract_portrait(role, img)
            lib.update(role, image=out, model="")

        self.run(job, self.refresh)

    def vip_download_images(self):
        if not self._is_vip_active():
            if messagebox.askyesno("VIP 专属功能", "按需求自动联网搜图下载（最多 99 张）为 VIP 版功能。\n免费版请点击「上传图片」使用本地素材。\n\n是否现在打开 VIP 配置？"):
                self.open_vip_modal()
            return
        role = self.role.get()
        name = self.char_name.get().strip() or role
        req = self.img_req.get().strip()
        cnt = int(self.img_count.get())
        holder = {}
        self.run(
            lambda: holder.update(api.vip_search_images(role, name, req, count=cnt, tier="paid")),
            lambda: (self.refresh(), messagebox.showinfo("VIP 智能搜图", f"搜索词：{holder.get('query', '')}\n已保存：{holder.get('saved', 0)} 张")),
        )

    def pick_audio(self):
        path = filedialog.askopenfilename(filetypes=[("音频", "*.wav *.mp3 *.ogg *.flac *.m4a")])
        if path:
            self.voice_ref.set(path)

    def vip_download_audio(self):
        if not self._is_vip_active():
            if messagebox.askyesno("VIP 专属功能", "按需求自动搜索下载音源为 VIP 版功能。\n免费版请点击「上传音频」使用本地素材。\n\n是否现在打开 VIP 配置？"):
                self.open_vip_modal()
            return
        role = self.role.get()
        name = self.char_name.get().strip() or role
        req = self.voice_search_req.get().strip()
        holder = {}
        self.run(
            lambda: holder.update(api.vip_search_audio(role, name, req, tier="paid")),
            lambda: messagebox.showinfo("VIP 音源检索", f"{holder.get('advice', '')}\n找到候选来源：{len(holder.get('pages', []))} 个"),
        )

    def translate_line(self):
        src = self.subtitle.get().strip()
        if not src:
            raise ValueError("请先填写中文字幕")
        holder = []
        self.run(lambda: holder.append(api.translate(src)), lambda: self.japanese.set(holder[0]))

    def upload_voice_line(self):
        ref = self.voice_ref.get().strip()
        if not ref:
            raise ValueError("请先上传本地音频文件")
        scene = SCENE_ZH_TO_ID.get(self.scene_zh.get(), "custom")
        emo_val = self.voice_emotion.get()
        emotions = [emo_val] if emo_val and emo_val != "自动判断" else None
        self.run(
            lambda: lib.add_voice(self.role.get(), ref, self.subtitle.get(), scene, self.japanese.get(), emotions=emotions, tone_note=self.voice_tone_note.get()),
            self.refresh,
        )

    def synth_voice_line(self):
        ref = self.voice_ref.get().strip()
        if not ref:
            raise ValueError("合成语音需要先上传一段本地参考音频")
        scene = SCENE_ZH_TO_ID.get(self.scene_zh.get(), "custom")
        emo_override = "" if self.voice_emotion.get() == "自动判断" else self.voice_emotion.get()
        role = self.role.get()
        backend = "gsv-local" if api.preferred_gsv(role) else "qwen-local"
        self.run(
            lambda: api.synth(
                role, ref, self.japanese.get(), self.subtitle.get(),
                scene=scene, backend=backend, emotion_override=emo_override, tone_note=self.voice_tone_note.get(),
            ),
            self.refresh,
        )

    def preview_selected_voice(self):
        line = self.line_label_map.get(self.voice_selected_label.get())
        if not line:
            raise ValueError("请先从下拉列表选择一条台词")
        import winsound
        winsound.PlaySound(str(lib.inside(lib.ROOT, line["audio"])), winsound.SND_FILENAME | winsound.SND_ASYNC)

    def save_voice_rating(self):
        line = self.line_label_map.get(self.voice_selected_label.get())
        if not line:
            raise ValueError("请先选择一条已有台词")
        lib.rate_voice(
            self.role.get(),
            line["id"],
            self.voice_rating.get(),
            review_note=self.voice_review.get(),
            tone_note=self.voice_tone_note.get(),
            emotion=self.voice_emotion.get(),
        )
        self.refresh()
        self.status.set(f"已保存评价：{self.voice_rating.get()}★")

    def create_custom_motion(self):
        desc = self.motion_desc.get().strip()
        if not desc:
            raise ValueError("请用中文描述想要的动作，例如：害羞捂脸、转圈欢呼")
        sec = float(self.motion_seconds.get().strip() or "2.0")
        tier = self._current_tier()
        holder = {}

        def job():
            res = motion_designer.design_motion(desc, seconds=sec, loop=self.motion_loop.get(), tier=tier, allow_fallback=True)
            holder["saved"] = motion_designer.save_motion(res["motion"])

        def done():
            m = holder["saved"]["motion"]
            self._refresh_motions_ui()
            self.status.set(f"已生成流畅动作「{m['label']}」（配额 {holder['saved']['custom_count']}/{motion_designer.MAX_SPECIAL_MOTIONS}）")
            messagebox.showinfo("动作生成完成", f"已生成流畅动作「{m['label']}」，可直接在下方点击「▶ 预览选中动作」。")

        self.run(job, done)

    def preview_motion(self):
        mid = self.motion_zh_to_id.get(self.motion_zh_selected.get())
        if not mid:
            raise ValueError("请先选择一个动作")
        target = motion_designer.motions_path()
        items = lib.read(target) if target.is_file() else lib.read(lib.STUDIO / "motions.json")
        self.run(lambda: motion_editor.preview_motion(self.role.get(), mid, items))

    def delete_custom_motion(self):
        mid = self.motion_zh_to_id.get(self.motion_zh_selected.get())
        if not mid:
            raise ValueError("请先选择一个自定义动作")
        motion_designer.delete_motion(mid)
        self._refresh_motions_ui()
        self.status.set("已删除自定义动作")

    def open_vip_modal(self):
        cfg = online.settings()
        win = tk.Toplevel(self.root)
        win.title("✦ VIP 版 · 免费版与 VIP 版对比及配置")
        win.configure(bg=PALETTE["bg"])
        win.transient(self.root)
        win.resizable(False, False)

        body = ttk.Frame(win, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="✦ 免费版 vs VIP 版", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(
            body,
            text="免费版免注册离线可用（支持搜索角色名和 IP，图片和音源需自行上传）；VIP 版接入大模型后可按描述自动搜图(最多99张)、搜音源、设计高级动作与人设。",
            style="Muted.TLabel",
            wraplength=680,
        ).pack(anchor="w", pady=(4, 14))

        cards = ttk.Frame(body)
        cards.pack(fill="x", pady=(0, 14))
        cards.columnconfigure(0, weight=1)
        cards.columnconfigure(1, weight=1)

        c1 = tk.Frame(cards, bg="#FFFFFF", highlightbackground=PALETTE["border"], highlightthickness=1, padx=14, pady=12)
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        tk.Label(c1, text="免费版（默认 · 免注册）", bg="#FFFFFF", fg=PALETTE["free_fg"], font=FONT_SECTION).pack(anchor="w")
        for line in [
            "✓ 无需注册登录，纯本地免费运行",
            "✓ 支持搜索角色名字和 IP 原设",
            "✓ 用户自主上传图片与音频素材",
            "✓ 本地一键抠图、Live2D 绑定与语音合成",
            "✓ 5 个基础动作 + 最多 10 个中文描述特殊动作",
        ]:
            tk.Label(c1, text=line, bg="#FFFFFF", fg=PALETTE["text"], font=FONT_SUB, anchor="w").pack(fill="x", pady=2)

        c2 = tk.Frame(cards, bg=PALETTE["vip_bg"], highlightbackground=PALETTE["vip"], highlightthickness=1, padx=14, pady=12)
        c2.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        tk.Label(c2, text="✦ VIP 版（云端大模型增强）", bg=PALETTE["vip_bg"], fg=PALETTE["vip_fg"], font=FONT_SECTION).pack(anchor="w")
        for line in [
            "✦ 包含免费版全部本地能力",
            "✦ 按描述联网智能搜图下载（大模型判定，最多 99 张）",
            "✦ 按需求自动搜索下载音源素材",
            "✦ 大模型深度整理角色人设、台词与流畅动作",
            "✦ API 密钥仅保存在本机，关闭即回归免费版",
        ]:
            tk.Label(c2, text=line, bg=PALETTE["vip_bg"], fg=PALETTE["text"], font=FONT_SUB, anchor="w").pack(fill="x", pady=2)

        form = ttk.Frame(body, style="Card.TFrame", padding=14)
        form.pack(fill="x")
        enabled = tk.BooleanVar(value=cfg.get("enabled") is True)
        ttk.Checkbutton(form, text="启用 VIP 云端大模型接口（关闭即为纯免费版）", variable=enabled, style="Card.TCheckbutton").grid(row=0, columnspan=2, sticky="w", pady=(0, 10))
        fields = []
        for idx, (key, title) in enumerate([("endpoint", "HTTPS 接口地址"), ("model", "模型名称"), ("api_key", "API Key")], 1):
            ttk.Label(form, text=title, style="Card.TLabel").grid(row=idx, column=0, sticky="w", padx=(0, 12), pady=4)
            entry = ttk.Entry(form, width=56, show="*" if key == "api_key" else "")
            entry.insert(0, cfg.get(key, ""))
            entry.grid(row=idx, column=1, sticky="ew", pady=4)
            fields.append(entry)

        btns = ttk.Frame(form, style="Inner.TFrame")
        btns.grid(row=4, columnspan=2, sticky="e", pady=(10, 0))

        def save():
            online.save(enabled.get(), *(f.get().strip() for f in fields))
            self._refresh_edition_badge()
            self.status.set("VIP 配置已保存" if enabled.get() else "已切换回免费版")
            if win.winfo_exists():
                win.destroy()

        ttk.Button(btns, text="测试连接", command=lambda: self.run(lambda: online.request_text("请回复 OK"), lambda: messagebox.showinfo("VIP 版", "云端接口连接正常！"))).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="保存配置", style="Vip.TButton", command=lambda: self.guard(save)).pack(side="left")

    online_settings = open_vip_modal

    def launch(self):
        if not lib.read(lib.PACKS / "active.json"):
            raise ValueError("当前作品尚未发布角色，请先点击「✦ 生成并发布桌宠」")
        os.startfile(lib.BASE / "桌宠.exe")

    def new_product(self):
        name = simpledialog.askstring("新建作品", "请输入新桌宠作品名称：")
        if name and name.strip():
            created = lib.create_product(name.strip()).name
            self.open_product(created)

    def open_product(self, name):
        if name == lib.BASE.name:
            return
        subprocess.Popen(
            [sys.executable, str(lib.STUDIO / "main.py")],
            env=dict(os.environ, PET_PRODUCT=name),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if not self.busy:
            self.root.destroy()

    def guard(self, func):
        try:
            func()
        except Exception as e:
            messagebox.showerror("星光工房", str(e))

    def run(self, func, done=None):
        if self.busy:
            return
        self.busy = True
        self.status.set("正在处理…")
        self.progress.start(12)

        def worker():
            try:
                result = func()
                error = None
            except Exception as e:
                result = None
                error = str(e)
            self.root.after(0, lambda: self.complete(result, error, done))

        threading.Thread(target=worker, daemon=True).start()

    def complete(self, result, error, done):
        self.busy = False
        self.progress.stop()
        self.status.set(("失败 · " + error) if error else "完成")
        if error:
            messagebox.showerror("星光工房", error)
        elif done:
            done()


def main():
    _enable_high_dpi()
    root = tk.Tk()
    app = Studio(root)
    if "--smoke-test" in sys.argv:
        root.update()
        app.open_vip_modal()
        root.update()
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
