"""Windows desktop authoring interface for the shared library, one-click pipeline, and providers."""
import base64
import ctypes
import json
import os
from pathlib import Path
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

# Visual palette — Starlight Rose & Pearl Lilac with Champagne Gold VIP accent
PALETTE = {
    "bg": "#FAF7FA",
    "surface": "#FFFFFF",
    "surface_alt": "#F5EEF4",
    "border": "#E6D8E4",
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
    "err_bg": "#FDECEF",
    "err_fg": "#B4233C",
}

FONT_BASE = ("Microsoft YaHei UI", 10)
FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")
FONT_TITLE = ("Microsoft YaHei UI", 14, "bold")
FONT_SUB = ("Microsoft YaHei UI", 9)
FONT_SECTION = ("Microsoft YaHei UI", 11, "bold")

STAGE_LABELS = [
    ("init", "1. 初始化产品与角色"),
    ("portrait", "2. 立绘准备与抠图"),
    ("rig", "3. Live2D 自动绑定"),
    ("voice", "4. 台词与语音包"),
    ("publish", "5. 打包发布角色包"),
    ("verify", "6. 自动验收测试"),
]


def _enable_high_dpi():
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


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
    style.map(
        "Primary.TButton",
        background=[("active", PALETTE["primary_hover"]), ("disabled", "#E2B5CA")],
        foreground=[("disabled", "#FFFFFF")],
    )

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
    style.map(
        "Vip.TButton",
        background=[("active", PALETTE["vip_hover"]), ("pressed", "#B56E0C")],
    )

    style.configure(
        "TEntry",
        fieldbackground="#FFFFFF",
        foreground=text,
        bordercolor=border,
        lightcolor=border,
        darkcolor=border,
        padding=(8, 5),
    )
    style.map("TEntry", bordercolor=[("focus", PALETTE["primary"])])

    style.configure(
        "TCombobox",
        fieldbackground="#FFFFFF",
        background=surface,
        foreground=text,
        bordercolor=border,
        arrowcolor=muted,
        padding=(6, 4),
    )
    style.map("TCombobox", bordercolor=[("focus", PALETTE["primary"])])

    style.configure("Card.TRadiobutton", background=surface, foreground=text, font=FONT_BASE)
    style.configure("Card.TCheckbutton", background=surface, foreground=text, font=FONT_BASE)

    style.configure("TNotebook", background=bg, borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure(
        "TNotebook.Tab",
        background=PALETTE["surface_alt"],
        foreground=muted,
        padding=(18, 9),
        font=FONT_BOLD,
        borderwidth=0,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", surface), ("active", "#EFE4EE")],
        foreground=[("selected", PALETTE["primary"]), ("active", text)],
    )

    style.configure(
        "Starlight.Horizontal.TProgressbar",
        troughcolor=PALETTE["surface_alt"],
        background=PALETTE["primary"],
        bordercolor=PALETTE["surface_alt"],
        lightcolor=PALETTE["primary"],
        darkcolor=PALETTE["primary"],
        thickness=5,
    )


class Studio:
    def __init__(self, root):
        self.root = root
        _configure_styles(root)
        root.title("星光工房 · 自定义桌宠工作台 · " + lib.BASE.name)
        root.geometry("1080x820")
        root.minsize(960, 720)

        published = lib.read(lib.PACKS / "active.json")
        roles = list(published)
        for path in sorted(lib.DRAFTS.glob("*.json")):
            data = lib.read(path)
            if path.stem not in roles and isinstance(data, dict) and data.get("id") == path.stem:
                roles.append(path.stem)

        self.role = tk.StringVar(value=next(iter(roles), "pet"))
        self.name = tk.StringVar()
        self.work = tk.StringVar()
        self.sources = tk.StringVar()
        self.reference = tk.StringVar()
        self.japanese = tk.StringVar()
        self.subtitle = tk.StringVar()
        self.scene = tk.StringVar(value="custom")
        self.backend = tk.StringVar(value="qwen-local")
        self.status = tk.StringVar(value="免费版已就绪 · 无需注册，所有本地模型可直接使用")
        self.filter = tk.StringVar()
        self.busy = False

        # One-click workflow form variables
        self.wf_product = tk.StringVar(value=lib.BASE.name)
        self.wf_role = tk.StringVar(value="pet")
        self.wf_name = tk.StringVar(value="新角色")
        self.wf_work = tk.StringVar(value="")
        self.wf_persona = tk.StringVar(value="元气温柔、喜欢陪伴聊天")
        self.wf_image = tk.StringVar(value="")
        self.wf_audio = tk.StringVar(value="")
        self.wf_tier = tk.StringVar(value="free")
        self.wf_prompt = tk.StringVar(value="")
        self.wf_actions = tk.StringVar(value="招手打招呼, 开心欢呼, 害羞捂脸")
        self.wf_match_note = tk.StringVar(value="提示：VIP 高级版会先检索角色是否存在并整理人设方案，供你修改后再出品。")
        self.wf_plan = None
        self.wf_last_exe = ""

        # Dialogue emotion / tone note & experience rating variables
        self.voice_emotion = tk.StringVar(value="自动判断")
        self.voice_tone_note = tk.StringVar(value="")
        self.voice_rating = tk.IntVar(value=5)
        self.voice_review = tk.StringVar(value="")

        # Custom keyword motion designer variables
        self.motion_keyword = tk.StringVar(value="")
        self.motion_seconds = tk.StringVar(value="2.0")
        self.motion_loop = tk.BooleanVar(value=False)

        container = ttk.Frame(root, padding=(18, 14, 18, 12))
        container.pack(fill="both", expand=True)

        self._build_header(container)
        self._build_character_bar(container, roles)

        tabs = ttk.Notebook(container)
        tabs.pack(fill="both", expand=True, pady=(12, 10))
        self.tabs = tabs

        wf_tab = ttk.Frame(tabs, style="Card.TFrame", padding=16)
        img_tab = ttk.Frame(tabs, style="Card.TFrame", padding=14)
        voice_tab = ttk.Frame(tabs, style="Card.TFrame", padding=14)
        model_tab = ttk.Frame(tabs, style="Card.TFrame", padding=14)

        tabs.add(wf_tab, text="✦ 一键生成")
        tabs.add(img_tab, text="搜索与选图")
        tabs.add(voice_tab, text="日语台词")
        tabs.add(model_tab, text="Live2D 与发布")

        self._build_workflow_tab(wf_tab)
        self._build_image_tab(img_tab)
        self._build_voice_tab(voice_tab)
        self._build_model_tab(model_tab)
        self._build_statusbar(container)

        self._refresh_edition_badge()
        self.load()

    def _build_header(self, parent):
        header = ttk.Frame(parent)
        header.pack(fill="x", pady=(0, 10))

        left = ttk.Frame(header)
        left.pack(side="left")
        ttk.Label(left, text="✦ 星光工房", style="Brand.TLabel").pack(side="left")

        self.edition_badge = tk.Label(
            left,
            text="免费版 · 免注册离线可用",
            bg=PALETTE["free_bg"],
            fg=PALETTE["free_fg"],
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=10,
            pady=3,
        )
        self.edition_badge.pack(side="left", padx=(10, 16))

        ttk.Label(left, text="产品", style="Muted.TLabel").pack(side="left")
        choices = [p.name for p in lib.PRODUCTS.iterdir() if (p / "角色包/active.json").is_file()]
        self.product_box = ttk.Combobox(left, values=choices, state="readonly", width=18)
        self.product_box.set(lib.BASE.name)
        self.product_box.pack(side="left", padx=(6, 8))
        self.product_box.bind("<<ComboboxSelected>>", lambda _: self.open_product(self.product_box.get()))
        ttk.Button(left, text="+ 新建产品", command=lambda: self.guard(self.new_product)).pack(side="left", padx=(0, 6))
        ttk.Button(left, text="产品目录", command=lambda: os.startfile(lib.BASE)).pack(side="left")

        right = ttk.Frame(header)
        right.pack(side="right")
        ttk.Button(right, text="本地模型目录", command=lambda: os.startfile(lib.MODELS)).pack(side="left", padx=(0, 8))
        ttk.Button(right, text="✦ VIP 版", style="Vip.TButton", command=lambda: self.guard(self.open_vip_modal)).pack(side="left")

    def _build_character_bar(self, parent, roles):
        bar = ttk.Frame(parent, style="Card.TFrame", padding=(14, 10))
        bar.pack(fill="x")

        ttk.Label(bar, text="当前编辑角色", style="CardMuted.TLabel").pack(side="left", padx=(0, 12))
        for label, var, width in [("ID", self.role, 12), ("名称", self.name, 14), ("作品", self.work, 24)]:
            ttk.Label(bar, text=label, style="Card.TLabel").pack(side="left")
            if var is self.role:
                self.selector = ttk.Combobox(bar, textvariable=var, values=roles, width=width)
                self.selector.pack(side="left", padx=(4, 12))
                self.selector.bind("<<ComboboxSelected>>", lambda _: self.guard(self.load))
            else:
                ttk.Entry(bar, textvariable=var, width=width).pack(side="left", padx=(4, 12))

        ttk.Button(bar, text="载入", command=lambda: self.guard(self.load)).pack(side="left", padx=(0, 6))
        ttk.Button(
            bar,
            text="保存资料",
            command=lambda: self.run(lambda: lib.update(self.role.get(), name=self.name.get(), work=self.work.get())),
        ).pack(side="left")
        ttk.Button(bar, text="启动桌宠", style="Primary.TButton", command=lambda: self.guard(self.launch)).pack(side="right")

    def _build_workflow_tab(self, parent):
        body = ttk.Frame(parent, style="Inner.TFrame")
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=11)
        body.columnconfigure(1, weight=9)
        body.rowconfigure(0, weight=1)

        # Left column: One-click setup form
        left = ttk.Frame(body, style="Inner.TFrame", padding=(0, 0, 16, 0))
        left.grid(row=0, column=0, sticky="nsew")

        ttk.Label(left, text="一键生成桌面宠物", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            left,
            text="默认使用本机免费模型（免注册）。除基础动作（站立/走动/挥手/坐立/躺下）外最多设计 10 个特殊动作；多角色组队为「魔伊」专用。",
            style="CardMuted.TLabel",
            wraplength=500,
        ).pack(anchor="w", pady=(2, 12))

        grid = ttk.Frame(left, style="Inner.TFrame")
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)

        rows = [
            ("目标产品名", self.wf_product, "输入新名称将自动创建独立桌宠产品"),
            ("角色 ID", self.wf_role, "小写英文字母开头，例如 miku / illya"),
            ("角色名称", self.wf_name, "桌宠对话框显示的中文名"),
            ("所属作品", self.wf_work, "可选，辅助生成贴合人设的立绘与台词"),
            ("性格设定", self.wf_persona, "可选，例如：元气、傲娇、温柔治愈"),
        ]
        for idx, (lbl, var, hint) in enumerate(rows):
            ttk.Label(grid, text=lbl, style="Card.TLabel").grid(row=idx * 2, column=0, sticky="w", pady=(4, 0), padx=(0, 10))
            ttk.Entry(grid, textvariable=var).grid(row=idx * 2, column=1, sticky="ew", pady=(4, 0))
            ttk.Label(grid, text=hint, style="CardMuted.TLabel").grid(row=idx * 2 + 1, column=1, sticky="w", pady=(0, 4))

        # Optional reference image & audio pickers
        for lbl, var, pick_fn, hint in [
            ("参考立绘（可选）", self.wf_image, self._pick_wf_image, "留空则由本地 DreamShaper 8 生图并自动 U²-NetP 抠图"),
            ("参考音色（可选）", self.wf_audio, self._pick_wf_audio, "留空则先生成柔和提示音，随时可在「日语台词」升级语音"),
        ]:
            row_f = ttk.Frame(left, style="Inner.TFrame")
            row_f.pack(fill="x", pady=(6, 0))
            ttk.Label(row_f, text=lbl, style="Card.TLabel", width=15).pack(side="left")
            ttk.Entry(row_f, textvariable=var).pack(side="left", fill="x", expand=True, padx=(0, 6))
            ttk.Button(row_f, text="浏览", command=pick_fn).pack(side="left")
            ttk.Label(left, text=hint, style="CardMuted.TLabel").pack(anchor="w", padx=(118, 0), pady=(1, 2))

        # Free vs VIP tier selector
        tier_box = ttk.Frame(left, style="Inner.TFrame")
        tier_box.pack(fill="x", pady=(10, 12))
        ttk.Label(tier_box, text="生成引擎：", style="Card.TLabel").pack(side="left", padx=(0, 8))
        ttk.Radiobutton(
            tier_box,
            text="免费版（纯本地模型，免注册）",
            variable=self.wf_tier,
            value="free",
            style="Card.TRadiobutton",
        ).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(
            tier_box,
            text="✦ VIP 版（云端 API 增强）",
            variable=self.wf_tier,
            value="paid",
            style="Card.TRadiobutton",
        ).pack(side="left")

        actions = ttk.Frame(left, style="Inner.TFrame")
        actions.pack(fill="x", pady=(4, 0))
        ttk.Button(
            actions,
            text="✦ 检索人设并生成方案",
            command=lambda: self.guard(self.generate_plan),
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            actions,
            text="✦ 按当前方案出品桌宠",
            style="Primary.TButton",
            command=lambda: self.guard(self.start_one_click),
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            actions,
            text="启动生成成品",
            command=lambda: self.guard(self._launch_wf_output),
        ).pack(side="left")

        # Editable blueprint preview box (user reviews & edits before producing)
        plan_box = tk.Frame(left, bg=PALETTE["bg"], highlightbackground=PALETTE["border"], highlightthickness=1, padx=10, pady=8)
        plan_box.pack(fill="x", pady=(10, 0))
        tk.Label(plan_box, text="基本方案（可先修改再出品）", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BOLD).pack(anchor="w")
        tk.Label(plan_box, textvariable=self.wf_match_note, bg=PALETTE["bg"], fg=PALETTE["muted"], font=FONT_SUB, wraplength=500, justify="left").pack(anchor="w", pady=(2, 6))
        for lbl, var in [("立绘提示词", self.wf_prompt), ("推荐动作词", self.wf_actions)]:
            r = tk.Frame(plan_box, bg=PALETTE["bg"])
            r.pack(fill="x", pady=2)
            tk.Label(r, text=lbl, bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_SUB, width=10, anchor="w").pack(side="left")
            ttk.Entry(r, textvariable=var).pack(side="left", fill="x", expand=True)

        # Right column: Stage progress & live log
        right = ttk.Frame(body, style="Inner.TFrame")
        right.grid(row=0, column=1, sticky="nsew")

        ttk.Label(right, text="流水线阶段状态", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            right,
            text="支持断点续传：如中途中断，再次点击将自动跳过已完成阶段。",
            style="CardMuted.TLabel",
        ).pack(anchor="w", pady=(2, 10))

        self.stage_badges = {}
        stage_card = tk.Frame(right, bg=PALETTE["bg"], highlightbackground=PALETTE["border"], highlightthickness=1, padx=10, pady=8)
        stage_card.pack(fill="x", pady=(0, 10))
        for key, title in STAGE_LABELS:
            row = tk.Frame(stage_card, bg=PALETTE["bg"])
            row.pack(fill="x", pady=3)
            tk.Label(row, text=title, bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BASE).pack(side="left")
            badge = tk.Label(
                row,
                text="等待开始",
                bg=PALETTE["surface_alt"],
                fg=PALETTE["muted"],
                font=FONT_SUB,
                padx=8,
                pady=2,
            )
            badge.pack(side="right")
            self.stage_badges[key] = badge

        ttk.Label(right, text="运行日志", style="Card.TLabel").pack(anchor="w", pady=(4, 4))
        self.wf_log = tk.Text(
            right,
            height=12,
            wrap="word",
            bg="#FDFBFE",
            fg=PALETTE["text"],
            font=("Consolas", 9),
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
            padx=8,
            pady=8,
        )
        self.wf_log.pack(fill="both", expand=True)
        self._append_wf_log("星光工房已就绪。当前默认运行在【免费版 · 纯本地模式】，无需注册账号即可直接生成桌宠。")

    def _build_image_tab(self, parent):
        ttk.Label(parent, text="网页来源链接（空格分隔）", style="CardMuted.TLabel").pack(anchor="w")
        ttk.Entry(parent, textvariable=self.sources).pack(fill="x", pady=(2, 0))
        self.buttons(
            parent,
            ("搜索来源", self.discover),
            ("采集链接图片", self.collect),
            ("批量导入图片", self.upload),
            ("离线图库", lambda: os.startfile(lib.gallery())),
        )
        ttk.Label(parent, text="筛选本地素材", style="CardMuted.TLabel").pack(anchor="w")
        ttk.Entry(parent, textvariable=self.filter).pack(fill="x", pady=(2, 6))
        self.filter.trace_add("write", lambda *_: self.refresh())
        self.images = tk.Listbox(
            parent,
            exportselection=False,
            height=11,
            bg="#FFFFFF",
            fg=PALETTE["text"],
            selectbackground=PALETTE["primary"],
            selectforeground="#FFFFFF",
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
        )
        self.images.pack(fill="both", expand=True)
        self.buttons(
            parent,
            ("查看选中图", lambda: os.startfile(lib.inside(lib.ROOT, self.selected()))),
            ("设为桌宠立绘", self.select),
            ("从图片提取角色", self.cutout),
            ("本地文生图", lambda: self.draw(False)),
            ("本地图生图", lambda: self.draw(True)),
        )
        self.buttons(
            parent,
            ("ComfyUI 工作流", self.chibi),
            ("继续取回 Q 版", lambda: self.run(lambda: api.finish_chibi(self.role.get()), self.refresh)),
        )

    def _build_voice_tab(self, parent):
        for label, var in [("参考音频或待导入音频", self.reference), ("中文字幕（可自主编写/修改）", self.subtitle), ("日语台词", self.japanese)]:
            ttk.Label(parent, text=label, style="CardMuted.TLabel").pack(anchor="w")
            ttk.Entry(parent, textvariable=var).pack(fill="x", pady=(2, 4))
        bar = ttk.Frame(parent, style="Inner.TFrame")
        bar.pack(fill="x", pady=(2, 4))
        ttk.Label(bar, text="场景", style="Card.TLabel").pack(side="left", padx=(0, 4))
        ttk.Combobox(bar, textvariable=self.scene, values=lib.SCENES, state="readonly", width=13).pack(side="left")
        ttk.Label(bar, text="情感", style="Card.TLabel").pack(side="left", padx=(10, 4))
        emo_choices = ["自动判断"] + list(emo.PROFILES.keys())
        ttk.Combobox(bar, textvariable=self.voice_emotion, values=emo_choices, state="readonly", width=12).pack(side="left")
        ttk.Label(bar, text="引擎", style="Card.TLabel").pack(side="left", padx=(10, 4))
        ttk.Combobox(bar, textvariable=self.backend, values=["qwen-local", "gpt-sovits", "gsv-local"], state="readonly", width=12).pack(side="left")
        ttk.Label(bar, text="语气补充", style="Card.TLabel").pack(side="left", padx=(10, 4))
        ttk.Entry(bar, textvariable=self.voice_tone_note).pack(side="left", fill="x", expand=True)
        self.buttons(
            parent,
            ("选音频文件", self.pick_audio),
            ("采集 FGO 原声", self.capture),
            ("中文生成日语稿", self.translate),
            ("导入日语音频", self.upload_voice),
            ("按情感合成日语", self.synth),
            ("保存台词修改", self.save_voice_edit),
        )
        self.voices = tk.Listbox(
            parent,
            height=7,
            exportselection=False,
            bg="#FFFFFF",
            fg=PALETTE["text"],
            selectbackground=PALETTE["primary"],
            selectforeground="#FFFFFF",
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
        )
        self.voices.pack(fill="both", expand=True, pady=(2, 6))
        self.voices.bind("<<ListboxSelect>>", lambda _: self._on_voice_select())

        # Voice experience rating & feedback card
        rate_card = tk.Frame(parent, bg=PALETTE["bg"], highlightbackground=PALETTE["border"], highlightthickness=1, padx=10, pady=8)
        rate_card.pack(fill="x", pady=(0, 4))
        top_r = tk.Frame(rate_card, bg=PALETTE["bg"])
        top_r.pack(fill="x")
        tk.Label(top_r, text="语音体验打分：", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BOLD).pack(side="left")
        for s in range(1, 6):
            ttk.Radiobutton(top_r, text=f"{s}★", variable=self.voice_rating, value=s).pack(side="left", padx=3)
        tk.Label(top_r, text="体验反馈 / 语气改进建议：", bg=PALETTE["bg"], fg=PALETTE["muted"], font=FONT_SUB).pack(side="left", padx=(12, 4))
        ttk.Entry(top_r, textvariable=self.voice_review).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(top_r, text="保存打分", style="Primary.TButton", command=lambda: self.guard(self.save_voice_rating)).pack(side="left")

        self.buttons(
            parent,
            ("试听选中台词", self.preview),
            ("设为参考音色", self.use_reference),
            ("本地识别日语", self.recognize),
        )

    def _build_model_tab(self, parent):
        self.current = ttk.Label(parent, style="Card.TLabel")
        self.current.pack(anchor="w", pady=(0, 10))

        # Keyword-driven custom smooth motion designer card
        design_card = tk.Frame(parent, bg=PALETTE["bg"], highlightbackground=PALETTE["border"], highlightthickness=1, padx=12, pady=10)
        design_card.pack(fill="x", pady=(0, 10))
        dhead = tk.Frame(design_card, bg=PALETTE["bg"])
        dhead.pack(fill="x")
        tk.Label(dhead, text="✦ 关键词自定义流畅动作设计", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_SECTION).pack(side="left")
        self.motion_quota_label = tk.Label(
            dhead,
            text="",
            bg=PALETTE["free_bg"],
            fg=PALETTE["free_fg"],
            font=FONT_SUB,
            padx=8,
            pady=2,
        )
        self.motion_quota_label.pack(side="right")
        tk.Label(
            design_card,
            text="除基础动作（站立、走动、挥手、坐立、躺下）外，每个角色最多设计 10 个特殊动作。输入关键词即可生成首尾平滑衔接的连续关键帧。",
            bg=PALETTE["bg"],
            fg=PALETTE["muted"],
            font=FONT_SUB,
            wraplength=920,
        ).pack(anchor="w", pady=(2, 8))
        drow = tk.Frame(design_card, bg=PALETTE["bg"])
        drow.pack(fill="x")
        tk.Label(drow, text="动作关键词", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BASE).pack(side="left", padx=(0, 6))
        ttk.Entry(drow, textvariable=self.motion_keyword, width=24).pack(side="left", padx=(0, 10))
        tk.Label(drow, text="时长(秒)", bg=PALETTE["bg"], fg=PALETTE["text"], font=FONT_BASE).pack(side="left", padx=(0, 4))
        ttk.Entry(drow, textvariable=self.motion_seconds, width=6).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(drow, text="循环", variable=self.motion_loop).pack(side="left", padx=(0, 10))
        ttk.Button(drow, text="✦ 生成流畅动作", style="Primary.TButton", command=lambda: self.guard(self.create_custom_motion)).pack(side="left", padx=(0, 6))
        ttk.Button(drow, text="预览选中动作", command=lambda: self.guard(self.preview_motion)).pack(side="left", padx=(0, 6))
        ttk.Button(drow, text="删除自定义动作", command=lambda: self.guard(self.delete_custom_motion)).pack(side="left")
        self._refresh_motion_quota()

        self.motion = tk.StringVar(value="wave")
        line = ttk.Frame(parent, style="Inner.TFrame")
        line.pack(fill="x", pady=8)
        ttk.Label(line, text="动作槽", style="Card.TLabel").pack(side="left")
        self.motion_box = ttk.Combobox(line, textvariable=self.motion, values=self._motion_ids(), state="readonly", width=18)
        self.motion_box.pack(side="left", padx=8)
        ttk.Button(line, text="导入动作文件", command=lambda: self.guard(self.import_motion)).pack(side="left")
        ttk.Button(line, text="编辑动作曲线", command=lambda: self.guard(lambda: motion_editor.curves(self))).pack(side="left", padx=8)
        ttk.Button(line, text="标定行走关节", command=lambda: self.guard(lambda: motion_editor.joints(self))).pack(side="left")
        ttk.Button(line, text="正面自动绑定", command=lambda: self.guard(lambda: motion_editor.front(self))).pack(side="left", padx=8)
        self.buttons(
            parent,
            ("✦ 一键自动绑定", lambda: self.run(lambda: lib.auto_rig(self.role.get()), self.refresh)),
            ("导入 Cubism 模型", self.import_model),
            ("用面部选区制作模型", self.rig),
            ("发布角色包", lambda: self.run(lambda: lib.publish(self.role.get()), self.refresh)),
            ("自动验收", lambda: self.run(lambda: lib.verify_product(self.role.get()), lambda: messagebox.showinfo("自动验收", "桌宠自检与模型测试全部通过！"))),
        )

    def _build_statusbar(self, parent):
        bar = ttk.Frame(parent)
        bar.pack(fill="x")
        ttk.Label(bar, textvariable=self.status, style="Muted.TLabel").pack(side="left")
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=180, style="Starlight.Horizontal.TProgressbar")
        self.progress.pack(side="right")

    def _refresh_edition_badge(self):
        st = online.status()
        if st["enabled"] and st["configured"] and st["key_present"]:
            self.edition_badge.configure(text="✦ VIP 版 · 云端 API 已就绪", bg=PALETTE["vip_bg"], fg=PALETTE["vip_fg"])
        else:
            self.edition_badge.configure(text="免费版 · 免注册离线可用", bg=PALETTE["free_bg"], fg=PALETTE["free_fg"])

    def _pick_wf_image(self):
        path = filedialog.askopenfilename(filetypes=[("图片", "*.png *.jpg *.jpeg *.webp *.bmp")])
        if path:
            self.wf_image.set(path)

    def _pick_wf_audio(self):
        path = filedialog.askopenfilename(filetypes=[("音频", "*.wav *.mp3 *.ogg *.flac *.m4a")])
        if path:
            self.wf_audio.set(path)

    def _append_wf_log(self, text):
        self.wf_log.insert(tk.END, text + "\n")
        self.wf_log.see(tk.END)

    def _set_stage_badge(self, key, text, tone="muted"):
        badge = self.stage_badges.get(key)
        if not badge:
            return
        colors = {
            "muted": (PALETTE["surface_alt"], PALETTE["muted"]),
            "running": (PALETTE["vip_bg"], PALETTE["vip_fg"]),
            "ok": (PALETTE["ok_bg"], PALETTE["ok_fg"]),
            "warn": (PALETTE["warn_bg"], PALETTE["warn_fg"]),
            "err": (PALETTE["err_bg"], PALETTE["err_fg"]),
        }
        bg, fg = colors.get(tone, colors["muted"])
        badge.configure(text=text, bg=bg, fg=fg)

    def _launch_wf_output(self):
        target = Path(self.wf_last_exe) if self.wf_last_exe else (lib.BASE / "桌宠.exe")
        if not target.is_file():
            raise ValueError("尚未生成可运行的桌宠程序")
        os.startfile(target)

    def _motion_ids(self):
        target = motion_designer.motions_path()
        items = lib.read(target) if target.is_file() else lib.read(lib.STUDIO / "motions.json")
        return [m["id"] for m in items]

    def _refresh_motion_quota(self):
        if not hasattr(self, "motion_quota_label"):
            return
        used = len(motion_designer.list_custom_motions())
        limit = motion_designer.MAX_SPECIAL_MOTIONS
        full = used >= limit
        self.motion_quota_label.configure(
            text=f"特殊动作配额：{used} / {limit}",
            bg=PALETTE["warn_bg"] if full else PALETTE["free_bg"],
            fg=PALETTE["warn_fg"] if full else PALETTE["free_fg"],
        )

    def delete_custom_motion(self):
        mid = self.motion.get().strip()
        motion_designer.delete_motion(mid)
        ids = self._motion_ids()
        self.motion_box.configure(values=ids)
        self.motion.set(ids[0] if ids else "wave")
        self._refresh_motion_quota()
        self.status.set(f"已删除自定义动作：{mid}")

    def create_custom_motion(self):
        kw = self.motion_keyword.get().strip()
        if not kw:
            raise ValueError("请输入动作关键词，例如：害羞捂脸、转圈欢呼")
        sec_str = self.motion_seconds.get().strip()
        sec = float(sec_str) if sec_str else None
        tier = self.wf_tier.get()
        holder = {}

        def job():
            res = motion_designer.design_motion(kw, seconds=sec, loop=self.motion_loop.get(), tier=tier, allow_fallback=True)
            holder["saved"] = motion_designer.save_motion(res["motion"])
            holder["provider"] = res["provider"]

        def done():
            m = holder["saved"]["motion"]
            self.motion_box.configure(values=self._motion_ids())
            self.motion.set(m["id"])
            self._refresh_motion_quota()
            self.status.set(f"已生成流畅动作「{m['label']}」({m['id']}，{m['seconds']}s，引擎：{holder['provider']})")
            messagebox.showinfo("自定义动作设计", f"已生成并保存动作「{m['label']}」（ID: {m['id']}）\n可点击「预览选中动作」或「编辑动作曲线」微调。")

        self.run(job, done)

    def preview_motion(self):
        role = self.role.get().strip()
        action = self.motion.get().strip()
        target = motion_designer.motions_path()
        items = lib.read(target) if target.is_file() else lib.read(lib.STUDIO / "motions.json")
        self.run(lambda: motion_editor.preview_motion(role, action, items))

    def generate_plan(self):
        name = self.wf_name.get().strip()
        if not name:
            raise ValueError("请先填写角色名称")
        work = self.wf_work.get().strip()
        persona = self.wf_persona.get().strip()
        tier = self.wf_tier.get()
        holder = {}
        self._append_wf_log(f"\n>>> 正在检索角色并生成基本方案：{name}（模式={tier}）...")

        def job():
            holder["plan"] = planner.research_character(name, work=work, persona=persona, tier=tier, allow_fallback=True)

        def done():
            plan = holder["plan"]
            self.wf_plan = plan
            if plan.get("work"):
                self.wf_work.set(plan["work"])
            if plan.get("persona"):
                self.wf_persona.set(plan["persona"])
            self.wf_prompt.set(plan.get("portrait_prompt", ""))
            self.wf_actions.set(", ".join(plan.get("recommended_actions") or []))
            badge = "【已知角色】" if plan.get("exists_known") else "【原创/本地方案】"
            self.wf_match_note.set(f"{badge} {plan.get('match_note', '')}（来源：{plan.get('provider')}）")
            self._append_wf_log(f"✓ 方案已就绪：{badge} {plan.get('match_note', '')}")
            self._append_wf_log(f"  人设：{plan.get('persona', '')}")
            self._append_wf_log(f"  推荐动作：{', '.join(plan.get('recommended_actions') or [])}")
            self._append_wf_log("  你可以在左侧修改人设、立绘提示词和推荐动作，确认无误后点击「✦ 按当前方案出品桌宠」。")

        self.run(job, done)

    def start_one_click(self):
        product = self.wf_product.get().strip()
        role = self.wf_role.get().strip()
        name = self.wf_name.get().strip()
        if not product or not role or not name:
            raise ValueError("请先填写目标产品名、角色 ID 和角色名称")
        tier = self.wf_tier.get()
        if tier == "paid" and not pipeline.tier_capabilities("paid")["paid_ready"]:
            if not messagebox.askyesno(
                "VIP 版未配置",
                "当前尚未在「✦ VIP 版」中启用云端 API。\n是否自动回退到免费版（本地模型）继续生成？",
            ):
                self.open_vip_modal()
                return

        for key, _ in STAGE_LABELS:
            self._set_stage_badge(key, "进行中…", "running")
        self._append_wf_log(f"\n>>> 启动按方案出品：{product} / {role} ({name}) · 模式={tier}")

        plan = dict(self.wf_plan or {})
        plan.update(
            name=name,
            work=self.wf_work.get().strip(),
            persona=self.wf_persona.get().strip(),
            portrait_prompt=self.wf_prompt.get().strip(),
            recommended_actions=[x.strip() for x in self.wf_actions.get().replace("，", ",").split(",") if x.strip()],
        )
        holder = {}

        def job():
            holder["result"] = planner.produce_from_plan(
                product=product,
                role=role,
                plan=plan,
                image_path=self.wf_image.get().strip(),
                voice_ref=self.wf_audio.get().strip(),
                tier=tier,
            )

        def finish():
            res = holder["result"]
            for key, _ in STAGE_LABELS:
                info = res["stages"].get(key)
                if not info:
                    self._set_stage_badge(key, "已跳过", "muted")
                elif info["status"] == "done":
                    self._set_stage_badge(key, f"完成 · {info.get('seconds', 0)}s", "ok")
                elif info["status"] == "fallback_static":
                    self._set_stage_badge(key, "静态立绘回退", "warn")
                else:
                    self._set_stage_badge(key, info["status"], "err")
            out = res["output"]
            self.wf_last_exe = out["exe"]
            self._append_wf_log(f"✓ 成品已生成：{out['version']}")
            if out.get("custom_motions"):
                self._append_wf_log(f"✓ 已自动写入自定义动作：{', '.join(out['custom_motions'])}")
            self._append_wf_log(f"✓ 运行路径：{out['exe']}（验收：{'通过' if out['verified'] else '未通过/跳过'}）")
            choices = [p.name for p in lib.PRODUCTS.iterdir() if (p / "角色包/active.json").is_file()]
            self.product_box.configure(values=choices)
            self.product_box.set(lib.BASE.name)
            self.motion_box.configure(values=self._motion_ids())
            self.role.set(role)
            self.load()
            messagebox.showinfo("星光工房", f"桌宠「{name}」已按你的方案出品完成！\n点击「启动生成成品」即可体验，也可切到「日语台词」试听并打分。")

        self.run(job, finish)

    def open_vip_modal(self):
        cfg = online.settings()
        win = tk.Toplevel(self.root)
        win.title("✦ VIP 版 · 云端大模型增强与版本对比")
        win.configure(bg=PALETTE["bg"])
        win.transient(self.root)
        win.resizable(False, False)

        body = ttk.Frame(win, padding=20)
        body.pack(fill="both", expand=True)

        ttk.Label(body, text="✦ 免费版 vs VIP 版", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(
            body,
            text="免费版无需注册账号、永久本地离线可用；VIP 版支持接入你自己的云端 API（兼容 OpenAI Chat Completions），获得更强人设台词与翻译质量。",
            style="Muted.TLabel",
            wraplength=680,
        ).pack(anchor="w", pady=(4, 14))

        cards = ttk.Frame(body)
        cards.pack(fill="x", pady=(0, 14))
        cards.columnconfigure(0, weight=1)
        cards.columnconfigure(1, weight=1)

        # Free tier card
        free_card = tk.Frame(cards, bg="#FFFFFF", highlightbackground=PALETTE["border"], highlightthickness=1, padx=14, pady=12)
        free_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        tk.Label(free_card, text="免费版（默认 · 免注册）", bg="#FFFFFF", fg=PALETTE["free_fg"], font=FONT_SECTION).pack(anchor="w")
        for item in [
            "✓ 无需注册登录，纯本地离线运行",
            "✓ 本地 DreamShaper 8 生图 + U²-NetP 抠图",
            "✓ 自动 Live2D 绑定 + 动作曲线编辑器",
            "✓ 本地 Qwen3-TTS / GPT-SoVITS / Whisper",
            "✓ 一键打包发布独立桌宠 EXE",
        ]:
            tk.Label(free_card, text=item, bg="#FFFFFF", fg=PALETTE["text"], font=FONT_SUB, anchor="w").pack(fill="x", pady=2)

        # VIP tier card
        vip_card = tk.Frame(cards, bg=PALETTE["vip_bg"], highlightbackground=PALETTE["vip"], highlightthickness=1, padx=14, pady=12)
        vip_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        tk.Label(vip_card, text="✦ VIP 版（云端 API 增强）", bg=PALETTE["vip_bg"], fg=PALETTE["vip_fg"], font=FONT_SECTION).pack(anchor="w")
        for item in [
            "✦ 包含免费版全部本地能力",
            "✦ 接入云端大模型定制高质量角色剧本",
            "✦ 更自然的日语台词与情绪路由",
            "✦ 预留云端生图 / 云端语音扩展路由",
            "✦ 密钥仅保存在本机，默认关闭绝不私自联网",
        ]:
            tk.Label(vip_card, text=item, bg=PALETTE["vip_bg"], fg=PALETTE["text"], font=FONT_SUB, anchor="w").pack(fill="x", pady=2)

        # API Config form
        form = ttk.Frame(body, style="Card.TFrame", padding=14)
        form.pack(fill="x")
        enabled = tk.BooleanVar(value=cfg.get("enabled") is True)
        ttk.Checkbutton(form, text="启用 VIP 云端文本接口（所有产品共享，关闭即纯免费本地模式）", variable=enabled, style="Card.TCheckbutton").grid(row=0, columnspan=2, sticky="w", pady=(0, 10))

        fields = []
        for idx, (key, title) in enumerate([("endpoint", "HTTPS 接口地址"), ("model", "主模型名称"), ("api_key", "API Key")], 1):
            ttk.Label(form, text=title, style="Card.TLabel").grid(row=idx, column=0, sticky="w", padx=(0, 12), pady=4)
            entry = ttk.Entry(form, width=56, show="*" if key == "api_key" else "")
            entry.insert(0, cfg.get(key, ""))
            entry.grid(row=idx, column=1, sticky="ew", pady=4)
            fields.append(entry)

        ttk.Label(
            form,
            text="提示：优先读取环境变量 PET_ONLINE_API_KEY。输入框中的密钥保存在本机 在线模型.local.json（已在 .gitignore 中排除）。",
            style="CardMuted.TLabel",
            wraplength=640,
        ).grid(row=4, columnspan=2, sticky="w", pady=(8, 10))

        btns = ttk.Frame(form, style="Inner.TFrame")
        btns.grid(row=5, columnspan=2, sticky="e")

        def save():
            online.save(enabled.get(), *(f.get().strip() for f in fields))
            self._refresh_edition_badge()
            self.status.set("VIP 云端接口配置已保存" if enabled.get() else "已切换回免费版（本地离线模式）")
            if win.winfo_exists():
                win.destroy()

        def test():
            self.run(
                lambda: online.request_text("请回复 OK"),
                lambda: messagebox.showinfo("VIP 云端接口", "连接成功，模型返回了有效响应！"),
            )

        ttk.Button(btns, text="测试已保存配置", command=test).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="保存配置", style="Vip.TButton", command=lambda: self.guard(save)).pack(side="left")

    # Backwards-compatible alias
    online_settings = open_vip_modal

    def launch(self):
        if not lib.read(lib.PACKS / "active.json"):
            raise ValueError("请先发布至少一位角色")
        os.startfile(lib.BASE / "桌宠.exe")

    def new_product(self):
        name = simpledialog.askstring("新建产品", "产品名称")
        if name:
            self.open_product(lib.create_product(name.strip()).name)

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

    def recognize(self):
        source = self.reference.get()
        result = []
        self.run(lambda: result.append(api.recognize(source)), lambda: self.japanese.set(result[0]))

    def draw(self, reference):
        image = self.selected() if reference else ""
        role = self.role.get()
        prompt = simpledialog.askstring(
            "本地生图",
            "英文提示词",
            initialvalue="chibi character, full body, cute anime illustration, clean line art, plain white background",
        )
        if prompt:
            self.run(lambda: api.local_picture(role, prompt, image), self.refresh)

    def buttons(self, parent, *items):
        bar = ttk.Frame(parent, style="Inner.TFrame")
        bar.pack(fill="x", pady=8)
        for label, func in items:
            ttk.Button(bar, text=label, command=lambda f=func: self.guard(f)).pack(side="left", padx=(0, 7))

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

    def load(self):
        d = lib.draft(self.role.get())
        if d["id"] not in self.selector["values"]:
            self.selector.configure(values=[*self.selector["values"], d["id"]])
        self.name.set(d["name"])
        self.work.set(d["work"])
        selected = lib.ROOT / "日语原声/已选声线/声线.json"
        entry = lib.read(selected).get(d["id"]) if selected.exists() else None
        self.reference.set(str(selected.parent / entry["sample"]) if entry else "")
        preferred = api.preferred_gsv(d["id"])
        self.backend.set("gsv-local" if preferred else "qwen-local")
        if preferred:
            self.reference.set(str(preferred))
        self.refresh()

    def refresh(self):
        self.items = [r for r in lib.read(lib.INDEX) if self.filter.get().lower() in json.dumps(r, ensure_ascii=False).lower()]
        self.images.delete(0, tk.END)
        for r in self.items:
            self.images.insert(tk.END, Path(r["file"]).name)
        d = lib.draft(self.role.get())
        self.current.config(text="当前立绘：" + (d["image"] or "未选择") + "\nLive2D 模型：" + (d["model"] or "未绑定"))
        self.voices.delete(0, tk.END)
        self.lines = d["lines"]
        for l in self.lines:
            stars = ("★" * int(l.get("rating", 0))) if l.get("rating") else "未评分"
            emo_tag = "/".join(l.get("emotions", [])) or "日常"
            tone = f" ({l['toneNote']})" if l.get("toneNote") else ""
            self.voices.insert(tk.END, f"[{stars}] [{emo_tag}] {l.get('origin', '日语原声')} · {l['text']}{tone}")

    def _on_voice_select(self):
        sel = self.voices.curselection()
        if not sel:
            return
        line = self.lines[sel[0]]
        self.subtitle.set(line.get("text", ""))
        self.japanese.set(line.get("japanese", ""))
        if line.get("events"):
            self.scene.set(line["events"][0])
        self.voice_emotion.set(line["emotions"][0] if line.get("emotions") else "自动判断")
        self.voice_tone_note.set(line.get("toneNote", ""))
        self.voice_rating.set(int(line.get("rating") or 5))
        self.voice_review.set(line.get("reviewNote", ""))

    def save_voice_edit(self):
        sel = self.voices.curselection()
        if not sel:
            raise ValueError("请先在下方列表选中一条台词")
        line = self.lines[sel[0]]
        lib.update_voice_line(
            self.role.get(),
            line["id"],
            text=self.subtitle.get(),
            japanese=self.japanese.get(),
            scene=self.scene.get(),
            emotion=self.voice_emotion.get(),
            tone_note=self.voice_tone_note.get(),
        )
        self.refresh()
        self.status.set("已保存台词与情感语气修改")

    def save_voice_rating(self):
        sel = self.voices.curselection()
        if not sel:
            raise ValueError("请先选中一条已生成的台词再打分")
        line = self.lines[sel[0]]
        lib.rate_voice(
            self.role.get(),
            line["id"],
            self.voice_rating.get(),
            review_note=self.voice_review.get(),
            tone_note=self.voice_tone_note.get(),
            emotion=self.voice_emotion.get(),
        )
        self.refresh()
        self.status.set(f"已保存体验打分：{self.voice_rating.get()}★")

    def selected(self):
        sel = self.images.curselection()
        if not sel:
            raise ValueError("请选择一张图片")
        return self.items[sel[0]]["file"]

    def select(self):
        lib.update(self.role.get(), image=self.selected(), model="")
        self.refresh()

    def cutout(self):
        role = self.role.get()
        image = self.selected()
        path = lib.inside(lib.ROOT, image)
        preview = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=740:490:force_original_aspect_ratio=decrease",
             "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"]
        )
        window = tk.Toplevel(self.root)
        window.title("框选要提取的角色")
        window.transient(self.root)
        ttk.Label(window, text="框选后可自动抠图。背景复杂或人物重叠时，沿边缘依次点出轮廓。").pack(padx=12, pady=8)
        mode = tk.StringVar(value="box")
        options = ttk.Frame(window)
        options.pack()
        ttk.Radiobutton(options, text="框选自动抠图", variable=mode, value="box").pack(side="left")
        ttk.Radiobutton(options, text="手动描轮廓", variable=mode, value="outline").pack(side="left")
        photo = tk.PhotoImage(data=base64.b64encode(preview))
        width, height = photo.width(), photo.height()
        area = tk.Canvas(window, width=width, height=height, highlightthickness=0)
        area.pack(padx=12)
        area.preview = photo
        area.create_image(0, 0, image=photo, anchor="nw")
        rectangle = area.create_rectangle(0, 0, width - 1, height - 1, outline="#ff72b4", width=2)
        start = [0, 0]
        selection = [0, 0, 1, 1]
        outline = []

        def clear_outline():
            outline.clear()
            area.delete("outline")

        ttk.Button(options, text="清除轮廓", command=clear_outline).pack(side="left")

        def begin(event):
            if mode.get() == "outline":
                outline.append((event.x / width, event.y / height))
                area.create_oval(event.x - 2, event.y - 2, event.x + 2, event.y + 2, fill="#ff72b4", outline="", tags="outline")
                if len(outline) > 1:
                    x, y = outline[-2]
                    area.create_line(x * width, y * height, event.x, event.y, fill="#ff72b4", width=2, tags="outline")
                return
            start[:] = event.x, event.y

        def drag(event):
            if mode.get() != "box":
                return
            x0, x1 = sorted((start[0], max(0, min(width, event.x))))
            y0, y1 = sorted((start[1], max(0, min(height, event.y))))
            selection[:] = x0 / width, y0 / height, x1 / width, y1 / height
            area.coords(rectangle, x0, y0, x1, y1)

        def extract():
            polygon = list(outline) if mode.get() == "outline" else None
            if polygon is not None and len(polygon) < 3:
                raise ValueError("请至少点击三个轮廓点")
            if polygon is None and (selection[2] - selection[0] < .02 or selection[3] - selection[1] < .02):
                raise ValueError("选区过小，请重新框选")
            box = list(selection)
            window.destroy()
            result = []

            def done():
                self.filter.set(Path(result[0]).name)
                self.images.selection_set(0)
                self.status.set("已加入透明立绘。可查看原尺寸，或选为桌宠立绘。")

            self.run(lambda: result.append(lib.extract_portrait(role, image, None if polygon else box, polygon)), done)

        area.bind("<Button-1>", begin)
        area.bind("<B1-Motion>", drag)
        ttk.Button(window, text="提取透明立绘", style="Primary.TButton", command=lambda: self.guard(extract)).pack(pady=10)

    def upload(self):
        files = filedialog.askopenfilenames(filetypes=[("图片", "*.png *.jpg *.jpeg *.webp *.bmp *.gif")])
        name = self.name.get()
        if files:
            self.run(lambda: [lib.import_picture(Path(f), [name]) for f in files], self.refresh)

    def discover(self):
        role = self.role.get()
        query = " ".join((self.name.get(), self.work.get(), "公式 キャラクター ビジュアル"))

        def done():
            d = lib.draft(role)
            self.sources.set(" ".join(d["sources"]))
            self.status.set("已记录 " + str(len(d["sources"])) + " 个网页，可在上方补充链接。")

        self.run(lambda: api.discover(role, query), done)

    def collect(self):
        role = self.role.get()
        urls = self.sources.get().split()

        def done():
            self.refresh()
            state = lib.draft(role)["lastCollection"]
            self.status.set("网页 %s · 已存 %s · 失败 %s" % (state["pages"], state["saved"], len(state["failed"])))

        self.run(lambda: api.collect(role, urls), done)

    def capture(self):
        number = simpledialog.askinteger(
            "FGO 日语原声",
            "输入 Atlas Academy 从者编号",
            initialvalue={"illya": 136, "kuro": 137, "miyu": 236}.get(self.role.get(), 0),
        )
        if number:
            role = self.role.get()
            self.run(lambda: api.collect_audio(role, number), lambda: os.startfile(lib.ROOT / "待核对原声" / role / str(number)))

    def pick_audio(self):
        path = filedialog.askopenfilename(filetypes=[("音频", "*.wav *.mp3 *.ogg *.flac *.m4a")])
        if path:
            self.reference.set(path)

    def voice_line(self):
        sel = self.voices.curselection()
        if not sel:
            raise ValueError("请选择一条日语台词")
        return lib.inside(lib.ROOT, self.lines[sel[0]]["audio"])

    def preview(self):
        import winsound
        winsound.PlaySound(str(self.voice_line()), winsound.SND_FILENAME | winsound.SND_ASYNC)

    def use_reference(self):
        self.reference.set(str(self.voice_line()))

    def upload_voice(self):
        emo_val = self.voice_emotion.get()
        emotions = [emo_val] if emo_val and emo_val != "自动判断" else None
        args = (self.role.get(), self.reference.get(), self.subtitle.get(), self.scene.get(), self.japanese.get())
        self.run(lambda: lib.add_voice(*args, emotions=emotions, tone_note=self.voice_tone_note.get()), self.refresh)

    def synth(self):
        args = (self.role.get(), self.reference.get(), self.japanese.get(), self.subtitle.get(), self.scene.get())
        backend = self.backend.get()
        ref_text = simpledialog.askstring("参考录音", "参考录音的日语原文") if backend == "gpt-sovits" else ""
        if ref_text is None:
            return
        emo_override = "" if self.voice_emotion.get() == "自动判断" else self.voice_emotion.get()
        tone_note = self.voice_tone_note.get().strip()
        self.run(
            lambda: api.synth(*args, backend=backend, ref_text=ref_text, emotion_override=emo_override, tone_note=tone_note),
            self.refresh,
        )

    def translate(self):
        source = self.subtitle.get()
        result = []
        self.run(lambda: result.append(api.translate(source)), lambda: self.japanese.set(result[0]))

    def chibi(self):
        role = self.role.get()
        picture = self.selected()
        workflow = filedialog.askopenfilename(title="选择 ComfyUI API 工作流", filetypes=[("JSON", "*.json")])
        if not workflow:
            return
        prompt = simpledialog.askstring("Q 版提示词", "输入提示词", initialvalue="全身正视 Q 版，保留参考图的发色、眼色与服饰，透明背景")
        if prompt:
            self.run(lambda: api.chibi(role, picture, workflow, prompt), self.refresh)

    def import_model(self):
        role = self.role.get()
        model = filedialog.askopenfilename(filetypes=[("Cubism 模型", "*.model3.json")])
        if model:
            lib.model_files(model)
            lib.update(role, model=model)
            self.refresh()

    def import_motion(self):
        path = filedialog.askopenfilename(filetypes=[("Cubism 动作", "*.motion3.json")])
        if path:
            role = self.role.get()
            action = self.motion.get()
            self.run(lambda: lib.attach_motion(role, action, path), self.refresh)

    def rig(self):
        role = self.role.get()
        d = lib.draft(role)
        marks = filedialog.askopenfilename(title="选择面部选区 JSON", filetypes=[("JSON", "*.json")])
        if not marks:
            return
        import uuid
        folder = lib.DRAFTS / (role + "-model-" + uuid.uuid4().hex[:8])

        def build():
            subprocess.run(
                [str(lib.PYTHON), str(lib.STUDIO / "rig.py"), str(lib.inside(lib.ROOT, d["image"])), str(folder), json.dumps(lib.read(marks))],
                check=True,
            )
            model = folder / "pet.model3.json"
            lib.model_files(model)
            lib.update(role, model=str(model))

        self.run(build, self.refresh)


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
