# 魔伊日语声线训练与试听

此版本使用 [GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS/tree/6d51ffceafbf240145619af4c92408a6e54b7924) 和 [v2 预训练权重](https://huggingface.co/lj1995/GPT-SoVITS)。本地入口是 `工作台/studio/gsv_illya.py`。支持离线日语训练与试听。工作台载入魔伊的伊莉雅时，默认使用 04 的参考原声 286H110，固定配置在 `产品/魔伊/试听记录/GPT-SoVITS-伊莉雅/评分.json`。无需单独启动 API。

## 小黑与美游

两人分别从 v2 预训练权重开始训练，训练清单和模型位于 `工作台/GPT-SoVITS/logs/kuro-ja-v2` 与 `工作台/GPT-SoVITS/logs/miyu-ja-v2`。原始音频保存在 `产品/魔伊/素材库/日语原声/双人训练原声库`，按 137 和 236 两个角色编号隔离。小黑使用 30 条共 99.4 秒，美游使用 30 条共 110.36 秒。每人独立完成 4 轮 SoVITS 和 5 轮 GPT 训练。

试听页位于 `产品/魔伊/试听记录/小黑美游同句评分.html`，不会自动发布。以下命令仅用现有样音刷新页面。将 `--preview` 换成 `--audition` 会覆盖该角色的五条试听，将其换成 `--train` 会覆盖该角色的微调权重。美游试听使用 CPU 推理，可提前设置 `$env:GSV_CPU_INFER='1'`。不同设备上的随机采样结果可能有差异。

```powershell
& ./工作台/GPT-SoVITS/.venv/Scripts/python.exe 工作台/studio/gsv_illya.py --role kuro --preview
& ./工作台/GPT-SoVITS/.venv/Scripts/python.exe 工作台/studio/gsv_illya.py --role miyu --preview
python 工作台/studio/gsv_compare.py
```

## 伊莉雅

在项目根目录用 PowerShell 执行。已有微调权重时，直接运行第一条即可。第二条仅重新打包页面。最后一条会重训并覆盖本次实验权重。

```powershell
& ./工作台/GPT-SoVITS/.venv/Scripts/python.exe 工作台/studio/gsv_illya.py --audition
& ./工作台/GPT-SoVITS/.venv/Scripts/python.exe 工作台/studio/gsv_illya.py --preview
& ./工作台/GPT-SoVITS/.venv/Scripts/python.exe 工作台/studio/gsv_illya.py --train
```

## 数据与结果

- 训练清单在 `工作台/GPT-SoVITS/logs/illya-ja-v2/dataset.json`，包含日服录音文件名、文本、时长与 SHA-256。原始文件位于 `产品/魔伊/素材库/日语原声/伊莉雅原声库`。使用 30 条共 102.76 秒，未使用合成音频。录音选择依据角色档案、说话人特征和转写，未逐条人工听审。
- 单卡小批量微调。SoVITS 4 轮共 120 次生成器更新，使用预训练判别器、梅尔频谱、特征匹配及 KL 损失。GPT 5 轮，每 3 条更新一次，共 50 次参数更新。最终权重为训练清单同目录下的 `illya-v2.pth` 和 `illya-v2.ckpt`。
- 试听输出在 `产品/魔伊/试听记录/GPT-SoVITS-伊莉雅`。每条使用同一组微调权重。参考录音依次为 136H060、136H061、136G043、286H110、136H011。语速 0.92，随机种子 705，04 重录使用 126。页面嵌入原声及合成 WAV，评分需复制回对话。
- 本机使用 Python 3.10 和 CUDA。项目内的 `.venv` 复用本机 Miniconda 的 medical_sft 环境提供的 PyTorch 2.11.0+cu128。额外依赖版本见 `工作台/studio/gsv-versions.txt`，另需 FFmpeg。迁移电脑需重建环境。
