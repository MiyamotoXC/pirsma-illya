using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Media;
using System.Net;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Microsoft.Win32;

internal sealed class StudioApp {
    // 默认本机编译为开发者版（无限权限、极简文案）；传入 /define:USER_EDITION 编译为用户分发版
#if USER_EDITION
    static readonly bool IsUserEdition = true;
#else
    static readonly bool IsUserEdition = false;
#endif

    static readonly string[,] ScenePairs = {
        {"startup", "开场问候"},
        {"tap", "点击互动"},
        {"morning", "早安问候"},
        {"noon", "午安问候"},
        {"evening", "晚间问候"},
        {"goodnight", "晚安告别"},
        {"birthday", "生日祝福"},
        {"focus_start", "专注开始"},
        {"focus_end", "专注结束"},
        {"break", "休息提醒"},
        {"custom", "日常自定义"},
    };

    readonly Window win;
    readonly string projectRoot;
    readonly string pythonExe;
    readonly string bridgeScript;
    readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 32 * 1024 * 1024 };

    Dictionary<string, object> state;
    string currentProduct = "魔伊";
    string currentRole = "";
    bool busy;
    bool syncingUi;
    volatile int activeBridgePid;
    volatile bool actionCanceled;

    readonly List<Dictionary<string, object>> imageItems = new List<Dictionary<string, object>>();
    readonly List<Dictionary<string, object>> lineItems = new List<Dictionary<string, object>>();
    readonly List<Dictionary<string, object>> motionItems = new List<Dictionary<string, object>>();
    readonly List<Dictionary<string, object>> roleItems = new List<Dictionary<string, object>>();
    readonly List<Dictionary<string, object>> themeItems = new List<Dictionary<string, object>>();
    readonly List<Dictionary<string, object>> knownCharacters = new List<Dictionary<string, object>>();
    readonly List<Dictionary<string, object>> suggestItems = new List<Dictionary<string, object>>();
    readonly List<Dictionary<string, object>> candidateItems = new List<Dictionary<string, object>>();
    readonly HashSet<string> selectedCandidateUrls = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    readonly Dictionary<string, Border> candidateCardBorders = new Dictionary<string, Border>(StringComparer.OrdinalIgnoreCase);
    readonly Dictionary<string, Border> candidateCheckBadges = new Dictionary<string, Border>(StringComparer.OrdinalIgnoreCase);
    int candidateRenderSeq;
    readonly DispatcherTimer suggestTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
    int suggestSeq;
    string lastAutoPersona = "";
    string lastAutoTitle = "";
    string artOriginFile = "";
    string artOriginPath = "";
    string artStageFile = "";
    string artStagePath = "";
    string artStageMode = "raw";
    SoundPlayer soundPlayer;

    StudioApp(string initialProduct) {
        string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
        projectRoot = File.Exists(Path.Combine(baseDir, "工作台", "studio", "studio_bridge.py"))
            ? baseDir
            : Path.GetFullPath(Path.Combine(baseDir, "..", ".."));
        pythonExe = Path.Combine(projectRoot, ".runtime", "Scripts", "python.exe");
        bridgeScript = Path.Combine(projectRoot, "工作台", "studio", "studio_bridge.py");
        if (!string.IsNullOrEmpty(initialProduct)) currentProduct = initialProduct;

        using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("Studio.xaml")) {
            win = (Window)XamlReader.Load(s);
        }

        InitChromeAndDefaults();
        BindEvents();
    }

    T Part<T>(string name) where T : class { return (T)win.FindName(name); }

    void InitChromeAndDefaults() {
        // 拖动窗口
        Part<UIElement>("titleBar").MouseLeftButtonDown += (s, e) => { if (e.ButtonState == MouseButtonState.Pressed) win.DragMove(); };
        Part<UIElement>("brandArea").MouseLeftButtonDown += (s, e) => { if (e.ButtonState == MouseButtonState.Pressed) win.DragMove(); };
        Part<Button>("minBtn").Click += (s, e) => { win.WindowState = WindowState.Minimized; };
        Part<Button>("closeBtn").Click += (s, e) => { win.Close(); };
        Part<Button>("cancelActionBtn").Click += (s, e) => CancelActiveAction();
        win.Closing += (s, e) => { if (activeBridgePid > 0) KillProcessTree(activeBridgePid); };

        // 场景与评分下拉选项
        var sceneBox = Part<ComboBox>("sceneBox");
        for (int i = 0; i < ScenePairs.GetLength(0); i++) sceneBox.Items.Add(ScenePairs[i, 1]);
        sceneBox.SelectedIndex = 1;

        var ratingBox = Part<ComboBox>("ratingBox");
        for (int i = 5; i >= 1; i--) ratingBox.Items.Add(i + " 分");
        ratingBox.SelectedIndex = 0;

        // 区分开发者极简一键模式与用户分发版
        if (IsUserEdition) {
            Part<TextBlock>("editionText").Text = "免费版";
            Part<Button>("vipBtn").Content = "VIP 版";
            Part<Button>("publishBtn").Content = "生成并发布桌宠";
            Part<TextBlock>("charHintText").Text = "性格留空将自动检索原设；免费版请自行上传本地形象与音频。";
            Part<Border>("imgVipTag").Visibility = Visibility.Visible;
            Part<TextBlock>("imgSearchHint").Text = "VIP 可按描述智能搜图并下载（最多 99 张）。";
            Part<TextBlock>("imgSearchHint").Visibility = Visibility.Visible;
            Part<TextBlock>("audioVipHint").Text = "按描述自动搜索音源与额外定制台词为 VIP 功能，基础问候与节日台词已免费自带。";
            Part<TextBlock>("audioVipHint").Visibility = Visibility.Visible;
            Part<Border>("customVoiceVipTag").Visibility = Visibility.Visible;
            Part<Border>("motionQuotaPill").Visibility = Visibility.Visible;
        } else {
            Part<TextBlock>("editionText").Text = "开发版 · 本地";
            Part<Button>("vipBtn").Content = "编辑 .env";
            Part<Button>("publishBtn").Content = "一键生成并启动";
            Part<TextBlock>("charHintText").Text = "";
            Part<TextBlock>("charHintText").Visibility = Visibility.Collapsed;
        }
    }

    void BindEvents() {
        // 侧栏页面切换
        var nav = Part<ListBox>("navList");
        string[] titles = { "角色", "形象", "语音", "动作" };
        FrameworkElement[] pages = {
            Part<FrameworkElement>("pageRole"),
            Part<FrameworkElement>("pageArt"),
            Part<FrameworkElement>("pageVoice"),
            Part<FrameworkElement>("pageMotion"),
        };
        nav.SelectionChanged += (s, e) => {
            int idx = nav.SelectedIndex;
            if (idx < 0 || idx >= pages.Length) return;
            Part<TextBlock>("pageTitle").Text = titles[idx];
            for (int i = 0; i < pages.Length; i++)
                pages[i].Visibility = i == idx ? Visibility.Visible : Visibility.Collapsed;
            Part<ScrollViewer>("scroller").ScrollToTop();
        };

        // 作品与角色切换
        Part<ComboBox>("productBox").SelectionChanged += (s, e) => {
            if (syncingUi) return;
            var sel = Part<ComboBox>("productBox").SelectedItem as string;
            if (!string.IsNullOrEmpty(sel) && sel != currentProduct) {
                currentProduct = sel;
                currentRole = "";
                artStagePath = "";
                RenderImageCandidates(null);
                RunAction("切换作品中...", new Dictionary<string, object> { { "action", "state" }, { "product", currentProduct } }, ApplyState);
            }
        };
        Part<ComboBox>("teamRoleBox").SelectionChanged += (s, e) => {
            if (syncingUi) return;
            int idx = Part<ComboBox>("teamRoleBox").SelectedIndex;
            if (idx >= 0 && idx < roleItems.Count) {
                currentRole = Str(roleItems[idx], "id");
                artStagePath = "";
                RunAction("加载角色中...", new Dictionary<string, object> { { "action", "state" }, { "product", currentProduct }, { "role", currentRole } }, ApplyState);
            }
        };
        Part<Button>("newProductBtn").Click += (s, e) => OnNewProduct();
        Part<Button>("openDirBtn").Click += (s, e) => {
            string dir = Str(state, "productDir");
            if (Directory.Exists(dir)) Process.Start(new ProcessStartInfo(dir) { UseShellExecute = true });
        };
        Part<Button>("launchBtn").Click += (s, e) => OnLaunchPet();
        Part<Button>("vipBtn").Click += (s, e) => {
            if (IsUserEdition) OpenVipDialog();
            else OpenEnvFile();
        };

        // 角色页（毫秒级本地实时模糊联想 + Bangumi 在线异步补全）
        suggestTimer.Tick += (s, e) => {
            suggestTimer.Stop();
            FetchOnlineSuggestions(Part<TextBox>("charNameBox").Text.Trim(), false);
        };
        var nameBox = Part<TextBox>("charNameBox");
        var pop = Part<Popup>("suggestPopup");
        var sList = Part<ListBox>("suggestList");
        nameBox.TextChanged += (s, e) => {
            if (syncingUi) return;
            string q = nameBox.Text.Trim();
            suggestTimer.Stop();
            if (q.Length == 0) { pop.IsOpen = false; return; }
            // 1. 立即执行内存模糊匹配（零延迟，输入瞬间即出下拉提示）
            var localHits = LocalFuzzyMatch(q);
            RenderSuggestions(localHits, false);
            // 2. 停顿 350ms 后在后台直连 Bangumi 补全更多二次元角色
            suggestTimer.Start();
        };
        nameBox.LostKeyboardFocus += (s, e) => { pop.IsOpen = false; };
        win.Deactivated += (s, e) => { pop.IsOpen = false; };
        win.LocationChanged += (s, e) => { pop.IsOpen = false; };
        nav.SelectionChanged += (s, e) => { pop.IsOpen = false; };
        nameBox.PreviewKeyDown += (s, e) => {
            if (e.Key == Key.Escape) { pop.IsOpen = false; }
            else if (e.Key == Key.Down && pop.IsOpen && sList.Items.Count > 0) {
                sList.SelectedIndex = Math.Min(sList.Items.Count - 1, sList.SelectedIndex + 1);
                e.Handled = true;
            } else if (e.Key == Key.Up && pop.IsOpen && sList.Items.Count > 0) {
                sList.SelectedIndex = Math.Max(0, sList.SelectedIndex - 1);
                e.Handled = true;
            } else if (e.Key == Key.Enter && pop.IsOpen && sList.Items.Count > 0) {
                if (sList.SelectedIndex < 0) sList.SelectedIndex = 0;
                ApplySelectedSuggestion();
                e.Handled = true;
            }
        };
        sList.PreviewMouseLeftButtonDown += (s, e) => {
            var dep = e.OriginalSource as DependencyObject;
            while (dep != null && !(dep is ListBoxItem)) dep = VisualTreeHelper.GetParent(dep);
            var lbi = dep as ListBoxItem;
            if (lbi != null) {
                sList.SelectedIndex = sList.ItemContainerGenerator.IndexFromContainer(lbi);
                ApplySelectedSuggestion();
                e.Handled = true;
            }
        };
        Part<Button>("searchIpBtn").Click += (s, e) => {
            string name = nameBox.Text.Trim();
            if (string.IsNullOrEmpty(name)) { Info("请先输入桌宠名字"); return; }
            suggestTimer.Stop();
            var localHits = LocalFuzzyMatch(name);
            RenderSuggestions(localHits, false);
            FetchOnlineSuggestions(name, true);
        };
        Part<Button>("saveRoleBtn").Click += (s, e) => {
            RunAction("保存角色设定...", new Dictionary<string, object> {
                { "action", "save_character" },
                { "product", currentProduct },
                { "role", currentRole },
                { "name", Part<TextBox>("charNameBox").Text.Trim() },
                { "persona", Part<TextBox>("charPersonaBox").Text.Trim() },
                { "userTitle", Part<TextBox>("userTitleBox").Text.Trim() },
            }, data => { ApplyState(data); SetStatus("角色设定已保存"); });
        };
        Part<Button>("publishBtn").Click += (s, e) => {
            RunAction(IsUserEdition ? "正在生成并发布桌宠..." : "正在一键生成并启动桌宠...", new Dictionary<string, object> {
                { "action", "publish_character" },
                { "product", currentProduct },
                { "role", currentRole },
                { "name", Part<TextBox>("charNameBox").Text.Trim() },
                { "persona", Part<TextBox>("charPersonaBox").Text.Trim() },
                { "userTitle", Part<TextBox>("userTitleBox").Text.Trim() },
            }, res => {
                ApplyState(res["state"] as Dictionary<string, object>);
                if (!IsUserEdition) {
                    string exe = Str(res, "exePath");
                    if (File.Exists(exe)) Process.Start(new ProcessStartInfo(exe) { UseShellExecute = true });
                    SetStatus("已生成并启动：" + currentProduct);
                } else {
                    SetStatus("发布完成");
                    Info("桌宠已发布完成，点击左侧「启动桌宠」即可使用。");
                }
            });
        };

        // 作品主题、AI 定制与聊天气泡实时预览
        Part<ComboBox>("themeBox").SelectionChanged += (s, e) => {
            if (syncingUi) return;
            int idx = Part<ComboBox>("themeBox").SelectedIndex;
            if (idx < 0 || idx >= themeItems.Count) return;
            string tid = Str(themeItems[idx], "id");
            RunAction("正在切换预设主题...", new Dictionary<string, object> {
                { "action", "save_theme" }, { "product", currentProduct }, { "role", currentRole }, { "themeId", tid },
            }, data => { ApplyState(data); SetStatus("主题与聊天气泡已切换（重启该桌宠生效）"); });
        };
        Part<Button>("aiThemeBtn").Click += (s, e) => {
            string req = Part<TextBox>("themePromptBox").Text.Trim();
            if (string.IsNullOrEmpty(req)) { Info("请输入想要的主题或聊天气泡风格描述"); return; }
            RunAction("正在 AI 定制主题与聊天气泡...", new Dictionary<string, object> {
                { "action", "design_theme" },
                { "product", currentProduct },
                { "role", currentRole },
                { "requirement", req },
                { "name", Part<TextBox>("charNameBox").Text.Trim() },
                { "persona", Part<TextBox>("charPersonaBox").Text.Trim() },
            }, res => {
                ApplyState(res["state"] as Dictionary<string, object>);
                var th = res["theme"] as Dictionary<string, object>;
                SetStatus("已生成并应用定制主题「" + Str(th, "label") + "」");
            });
        };
        RoutedPropertyChangedEventHandler<double> onBubbleSlider = (s, e) => {
            if (!syncingUi) RefreshLiveBubblePreview();
        };
        Part<Slider>("bubbleRadiusSlider").ValueChanged += onBubbleSlider;
        Part<Slider>("bubbleOpacitySlider").ValueChanged += onBubbleSlider;
        Part<Slider>("bubbleFontSlider").ValueChanged += onBubbleSlider;
        Part<CheckBox>("bubbleShadowChk").Click += (s, e) => { if (!syncingUi) RefreshLiveBubblePreview(); };
        TextChangedEventHandler onBubbleColor = (s, e) => { if (!syncingUi) RefreshLiveBubblePreview(); };
        Part<TextBox>("bubbleBgBox").TextChanged += onBubbleColor;
        Part<TextBox>("bubbleBorderBox").TextChanged += onBubbleColor;
        Part<TextBox>("bubbleTextBox").TextChanged += onBubbleColor;
        Part<Button>("saveBubbleBtn").Click += (s, e) => {
            var cur = state != null ? state["theme"] as Dictionary<string, object> : null;
            var payload = new Dictionary<string, object> {
                { "id", "custom" },
                { "label", Str(cur, "label") == "" ? "自定义主题" : Str(cur, "label") },
                { "accent", Str(cur, "accent") },
                { "accent2", Str(cur, "accent2") },
                { "grad1", Str(cur, "grad1") },
                { "grad2", Str(cur, "grad2") },
                { "grad3", Str(cur, "grad3") },
                { "bubbleBg", Part<TextBox>("bubbleBgBox").Text.Trim() },
                { "bubbleBorder", Part<TextBox>("bubbleBorderBox").Text.Trim() },
                { "text", Part<TextBox>("bubbleTextBox").Text.Trim() },
                { "bubbleRadius", Math.Round(Part<Slider>("bubbleRadiusSlider").Value, 1) },
                { "bubbleOpacity", Math.Round(Part<Slider>("bubbleOpacitySlider").Value / 100.0, 2) },
                { "bubbleFontSize", Math.Round(Part<Slider>("bubbleFontSlider").Value, 1) },
                { "bubbleShadow", Part<CheckBox>("bubbleShadowChk").IsChecked == true },
            };
            RunAction("正在保存自定义气泡与主题...", new Dictionary<string, object> {
                { "action", "save_custom_theme" }, { "product", currentProduct }, { "role", currentRole }, { "theme", payload },
            }, res => {
                ApplyState(res["state"] as Dictionary<string, object>);
                SetStatus("已保存自定义聊天气泡与主题（重启该桌宠立即生效）");
            });
        };
        Part<Button>("pickIconBtn").Click += (s, e) => {
            var dlg = new OpenFileDialog { Filter = "图标或图片|*.ico;*.png;*.jpg;*.jpeg;*.webp" };
            if (dlg.ShowDialog(win) != true) return;
            RunAction("正在生成并嵌入作品图标...", new Dictionary<string, object> {
                { "action", "set_product_icon" }, { "product", currentProduct }, { "role", currentRole }, { "imagePath", dlg.FileName },
            }, res => { ApplyState(res["state"] as Dictionary<string, object>); SetStatus("已更新该作品的桌面应用图标"); });
        };
        Part<Button>("portraitIconBtn").Click += (s, e) => {
            RunAction("正在用当前立绘生成并嵌入图标...", new Dictionary<string, object> {
                { "action", "set_product_icon" }, { "product", currentProduct }, { "role", currentRole }, { "imagePath", "" },
            }, res => { ApplyState(res["state"] as Dictionary<string, object>); SetStatus("已将当前立绘嵌入为该作品应用图标"); });
        };

        // 形象页：上传图片 -> 提取形象（可开关转为 Q 版，可重置原图） -> 设定桌宠形象（需保存确认）
        var iList = Part<ListBox>("imageList");
        iList.SelectionChanged += (s, e) => {
            if (syncingUi) return;
            var sel = SelectedImageIndices();
            if (sel.Count == 1) {
                var item = imageItems[sel[0]];
                SetArtPreview(Str(item, "file"), Str(item, "path"), GuessArtMode(Str(item, "name")), true);
            } else if (sel.Count > 1) {
                SetStatus("已选中 " + sel.Count + " 张图片，按 Del 键或右键可批量删除");
            }
        };
        iList.KeyDown += (s, e) => {
            if (e.Key == Key.Delete) { e.Handled = true; DeleteSelectedImages(); }
        };
        Part<MenuItem>("imgCtxPreview").Click += (s, e) => {
            var sel = SelectedImageIndices();
            if (sel.Count == 0) return;
            var item = imageItems[sel[0]];
            SetArtPreview(Str(item, "file"), Str(item, "path"), GuessArtMode(Str(item, "name")), true);
        };
        Part<MenuItem>("imgCtxView").Click += (s, e) => OpenArtViewer();
        Part<MenuItem>("imgCtxDelete").Click += (s, e) => DeleteSelectedImages();
        Part<Button>("delImgBtn").Click += (s, e) => DeleteSelectedImages();

        // 第一步：上传图片
        Part<Button>("uploadArtBtn").Click += (s, e) => {
            var dlg = new OpenFileDialog { Multiselect = true, Filter = "图片文件|*.png;*.jpg;*.jpeg;*.webp;*.bmp" };
            if (dlg.ShowDialog(win) != true) return;
            RunAction("正在上传图片到本作品素材库...", new Dictionary<string, object> {
                { "action", "upload_images" },
                { "product", currentProduct },
                { "role", currentRole },
                { "name", Part<TextBox>("charNameBox").Text.Trim() },
                { "files", dlg.FileNames },
                { "autoExtract", false },
            }, res => {
                string fRel = Str(res, "firstFile");
                string fPath = Str(res, "firstPath");
                ApplyState(res["state"] as Dictionary<string, object>);
                if (!string.IsNullOrEmpty(fRel) && File.Exists(fPath)) {
                    SetArtPreview(fRel, fPath, "raw", true);
                    SelectImageByRel(fRel);
                }
                SetStatus("已上传图片，可点击「提取形象」或直接「设定桌宠形象」");
            });
        };

        // 第二步：提取形象（支持内部开关「转为 Q 版」，结果在左侧预览，不直接覆盖正式形象）
        Part<Button>("extractArtBtn").Click += (s, e) => {
            string srcRel = !string.IsNullOrEmpty(artOriginFile) ? artOriginFile : artStageFile;
            if (string.IsNullOrEmpty(srcRel)) { Info("请先上传或在下方素材库选择一张图片"); return; }
            bool toChibi = Part<CheckBox>("chibiToggle").IsChecked == true;
            if (toChibi) {
                RunAction("正在按魔伊标准生成高质量 Q 版形象（请稍候）...", new Dictionary<string, object> {
                    { "action", "stylize_chibi" },
                    { "product", currentProduct },
                    { "role", currentRole },
                    { "file", srcRel },
                    { "name", Part<TextBox>("charNameBox").Text.Trim() },
                    { "commit", false },
                }, res => {
                    string outFile = Str(res, "file");
                    string outPath = Str(res, "path");
                    ApplyState(res["state"] as Dictionary<string, object>);
                    if (!string.IsNullOrEmpty(outFile) && File.Exists(outPath))
                        SetArtPreview(outFile, outPath, "chibi", false);
                    SetStatus("已生成 Q 版预览，满意请点「设定桌宠形象」，不满意可点「重置原图」");
                });
            } else {
                RunAction("正在智能提取角色透明形象...", new Dictionary<string, object> {
                    { "action", "extract_character" },
                    { "product", currentProduct },
                    { "role", currentRole },
                    { "file", srcRel },
                    { "commit", false },
                }, res => {
                    string outFile = Str(res, "file");
                    string outPath = Str(res, "path");
                    ApplyState(res["state"] as Dictionary<string, object>);
                    if (!string.IsNullOrEmpty(outFile) && File.Exists(outPath))
                        SetArtPreview(outFile, outPath, "extracted", false);
                    SetStatus("已提取透明形象预览，满意请点「设定桌宠形象」，不满意可点「重置原图」");
                });
            }
        };

        // 重置回原图
        Part<Button>("resetArtBtn").Click += (s, e) => {
            if (string.IsNullOrEmpty(artOriginFile) || !File.Exists(artOriginPath)) return;
            SetArtPreview(artOriginFile, artOriginPath, "raw", false);
            SetStatus("已重置为原图预览");
        };

        // 第三步：设定桌宠形象（带保存确认弹窗）
        Part<Button>("applyArtBtn").Click += (s, e) => {
            if (string.IsNullOrEmpty(artStageFile)) { Info("左侧暂无预览形象，请先上传或选择图片"); return; }
            string modeLabel = artStageMode == "chibi" ? "Q 版形象" : (artStageMode == "extracted" ? "提取后透明形象" : "当前原图");
            if (!ConfirmDialog("确认设定桌宠形象", "将使用左侧当前的「" + modeLabel + "」保存为桌宠的正式形象，确认保存吗？", "确认保存"))
                return;
            RunAction("正在保存桌宠形象...", new Dictionary<string, object> {
                { "action", "set_portrait" },
                { "product", currentProduct },
                { "role", currentRole },
                { "file", artStageFile },
                { "chibiReady", artStageMode == "chibi" },
            }, data => {
                ApplyState(data);
                SetStatus("已保存为当前桌宠正式形象");
            });
        };

        Part<Button>("viewArtBtn").Click += (s, e) => OpenArtViewer();
        Part<Button>("searchImgBtn").Click += (s, e) => {
            if (IsUserEdition && !IsOnlineEnabled()) { OpenVipDialog(); return; }
            int cnt;
            if (!int.TryParse(Part<TextBox>("imgCountBox").Text.Trim(), out cnt)) cnt = 12;
            cnt = Math.Max(1, Math.Min(99, cnt));
            RunAction("正在按条件搜索预览图...", new Dictionary<string, object> {
                { "action", "search_images" },
                { "product", currentProduct },
                { "role", currentRole },
                { "name", Part<TextBox>("charNameBox").Text.Trim() },
                { "requirement", Part<TextBox>("imgReqBox").Text.Trim() },
                { "count", cnt },
            }, res => {
                var r = res != null ? res["result"] as Dictionary<string, object> : null;
                RenderImageCandidates(ListObj(r, "candidates"));
                SetStatus(r != null && !string.IsNullOrEmpty(Str(r, "message")) ? Str(r, "message") : "预览图加载完成");
            });
        };
        Part<Button>("selectAllCandBtn").Click += (s, e) => {
            foreach (var c in candidateItems) selectedCandidateUrls.Add(Str(c, "url"));
            UpdateCandidateCardStyles();
        };
        Part<Button>("clearCandBtn").Click += (s, e) => {
            selectedCandidateUrls.Clear();
            UpdateCandidateCardStyles();
        };
        Part<Button>("dlSelectedImgBtn").Click += (s, e) => {
            if (selectedCandidateUrls.Count == 0) { Info("请先点击勾选至少一张想要的预览图"); return; }
            var urls = new List<string>(selectedCandidateUrls);
            RunAction("正在下载选中的 " + urls.Count + " 张图片到本地素材库...", new Dictionary<string, object> {
                { "action", "download_images" },
                { "product", currentProduct },
                { "role", currentRole },
                { "name", Part<TextBox>("charNameBox").Text.Trim() },
                { "requirement", Part<TextBox>("imgReqBox").Text.Trim() },
                { "urls", urls.ToArray() },
            }, res => {
                ApplyState(res["state"] as Dictionary<string, object>);
                var r = res["result"] as Dictionary<string, object>;
                string fRel = Str(r, "firstFile");
                string fPath = Str(r, "firstPath");
                if (!string.IsNullOrEmpty(fRel) && File.Exists(fPath)) {
                    SetArtPreview(fRel, fPath, "raw", true);
                    SelectImageByRel(fRel);
                }
                selectedCandidateUrls.Clear();
                UpdateCandidateCardStyles();
                SetStatus("已下载 " + (r != null && r.ContainsKey("saved") ? r["saved"] : 0) + " 张图片到本地素材库");
            });
        };

        // 语音页
        Part<Button>("pickAudioBtn").Click += (s, e) => {
            var dlg = new OpenFileDialog { Filter = "音频文件|*.wav;*.mp3;*.ogg;*.flac;*.m4a" };
            if (dlg.ShowDialog(win) == true) Part<TextBox>("refAudioBox").Text = dlg.FileName;
        };
        Part<Button>("searchAudioBtn").Click += (s, e) => {
            if (IsUserEdition && !IsOnlineEnabled()) { OpenVipDialog(); return; }
            RunAction("正在搜索音源...", new Dictionary<string, object> {
                { "action", "search_audio" },
                { "product", currentProduct },
                { "role", currentRole },
                { "name", Part<TextBox>("charNameBox").Text.Trim() },
                { "requirement", Part<TextBox>("audioReqBox").Text.Trim() },
            }, res => {
                var r = res["result"] as Dictionary<string, object>;
                Info(r != null ? Str(r, "advice") : "检索完成");
            });
        };
        Part<Button>("translateBtn").Click += (s, e) => {
            string sub = Part<TextBox>("subtitleBox").Text.Trim();
            if (string.IsNullOrEmpty(sub)) { Info("请先填写中文字幕"); return; }
            RunAction("正在生成日语台词...", new Dictionary<string, object> {
                { "action", "translate_line" }, { "product", currentProduct }, { "subtitle", sub },
            }, res => { Part<TextBox>("japaneseBox").Text = Str(res, "japanese"); SetStatus("日语台词已生成"); });
        };
        Part<Button>("basePackBtn").Click += (s, e) => {
            RunAction("正在生成标准基础问候与节日语音包...", new Dictionary<string, object> {
                { "action", "generate_base_pack" },
                { "product", currentProduct },
                { "role", currentRole },
                { "name", Part<TextBox>("charNameBox").Text.Trim() },
                { "persona", Part<TextBox>("charPersonaBox").Text.Trim() },
                { "userTitle", Part<TextBox>("userTitleBox").Text.Trim() },
                { "audio", Part<TextBox>("refAudioBox").Text.Trim() },
            }, res => {
                ApplyState(res["state"] as Dictionary<string, object>);
                var pk = res["pack"] as Dictionary<string, object>;
                SetStatus("已生成基础语音包（日常 " + pk["coreCount"] + " 条 + 问候/告别/节日 " + pk["greetingCount"] + " 条）");
            });
        };
        Part<Button>("importVoiceBtn").Click += (s, e) => {
            RunAction("正在导入音频...", new Dictionary<string, object> {
                { "action", "upload_voice" },
                { "product", currentProduct },
                { "role", currentRole },
                { "audio", Part<TextBox>("refAudioBox").Text.Trim() },
                { "subtitle", Part<TextBox>("subtitleBox").Text.Trim() },
                { "japanese", Part<TextBox>("japaneseBox").Text.Trim() },
                { "scene", SelectedSceneId() },
                { "emotion", Convert.ToString(Part<ComboBox>("emotionBox").SelectedItem) },
                { "toneNote", Part<TextBox>("toneNoteBox").Text.Trim() },
            }, data => { ApplyState(data); SetStatus("台词音频已导入"); });
        };
        Part<Button>("synthVoiceBtn").Click += (s, e) => {
            RunAction("正在合成台词语音...", new Dictionary<string, object> {
                { "action", "synth_voice" },
                { "product", currentProduct },
                { "role", currentRole },
                { "audio", Part<TextBox>("refAudioBox").Text.Trim() },
                { "subtitle", Part<TextBox>("subtitleBox").Text.Trim() },
                { "japanese", Part<TextBox>("japaneseBox").Text.Trim() },
                { "scene", SelectedSceneId() },
                { "emotion", Convert.ToString(Part<ComboBox>("emotionBox").SelectedItem) },
                { "toneNote", Part<TextBox>("toneNoteBox").Text.Trim() },
            }, data => { ApplyState(data); SetStatus("语音合成完成"); });
        };
        var vList = Part<ListBox>("voiceListBox");
        vList.SelectionChanged += (s, e) => {
            if (syncingUi) return;
            var sel = SelectedVoiceIndices();
            if (sel.Count == 1) OnSelectVoiceLine();
            else if (sel.Count > 1) SetStatus("已选中 " + sel.Count + " 条台词，按 Del 键或右键可批量删除");
        };
        vList.KeyDown += (s, e) => {
            if (e.Key == Key.Delete) { e.Handled = true; DeleteSelectedVoices(); }
        };
        Part<Button>("playVoiceBtn").Click += (s, e) => PlaySelectedVoice();
        Part<MenuItem>("voiceCtxPlay").Click += (s, e) => PlaySelectedVoice();
        Part<Button>("delVoiceBtn").Click += (s, e) => DeleteSelectedVoices();
        Part<MenuItem>("voiceCtxDelete").Click += (s, e) => DeleteSelectedVoices();
        Part<Button>("saveRateBtn").Click += (s, e) => {
            var sel = SelectedVoiceIndices();
            if (sel.Count == 0) { Info("请先在列表选择一条台词"); return; }
            int idx = sel[0];
            int score = 5 - Part<ComboBox>("ratingBox").SelectedIndex;
            RunAction("保存评价中...", new Dictionary<string, object> {
                { "action", "rate_voice" },
                { "product", currentProduct },
                { "role", currentRole },
                { "lineId", Str(lineItems[idx], "id") },
                { "rating", score },
                { "reviewNote", Part<TextBox>("reviewNoteBox").Text.Trim() },
                { "toneNote", Part<TextBox>("toneNoteBox").Text.Trim() },
                { "emotion", Convert.ToString(Part<ComboBox>("emotionBox").SelectedItem) },
            }, data => { ApplyState(data); SetStatus("已保存评价与情感设置"); });
        };

        // 动作页
        Part<Button>("genMotionBtn").Click += (s, e) => {
            string desc = Part<TextBox>("motionDescBox").Text.Trim();
            if (string.IsNullOrEmpty(desc)) { Info("请输入动作文字描述"); return; }
            RunAction("正在生成流畅动作...", new Dictionary<string, object> {
                { "action", "design_motion" },
                { "product", currentProduct },
                { "role", currentRole },
                { "description", desc },
                { "seconds", Part<TextBox>("motionSecBox").Text.Trim() },
                { "loop", Part<CheckBox>("motionLoopChk").IsChecked == true },
            }, res => {
                ApplyState(res["state"] as Dictionary<string, object>);
                Part<TextBox>("motionDescBox").Text = "";
                SetStatus("动作已生成");
            });
        };
        Part<Button>("previewMotionBtn").Click += (s, e) => {
            int idx = Part<ComboBox>("motionListBox").SelectedIndex;
            if (idx < 0 || idx >= motionItems.Count) { Info("请先选择一个动作"); return; }
            RunAction("正在打开动作预览...", new Dictionary<string, object> {
                { "action", "preview_motion" },
                { "product", currentProduct },
                { "role", currentRole },
                { "motionId", Str(motionItems[idx], "id") },
            }, res => SetStatus("预览完成"));
        };
        Part<Button>("delMotionBtn").Click += (s, e) => {
            int idx = Part<ComboBox>("motionListBox").SelectedIndex;
            if (idx < 0 || idx >= motionItems.Count) { Info("请先选择一个自定义动作"); return; }
            RunAction("正在删除动作...", new Dictionary<string, object> {
                { "action", "delete_motion" },
                { "product", currentProduct },
                { "role", currentRole },
                { "motionId", Str(motionItems[idx], "id") },
            }, data => { ApplyState(data); SetStatus("已删除自定义动作"); });
        };

        win.Closed += (s, e) => {
            if (soundPlayer != null) { soundPlayer.Stop(); soundPlayer.Dispose(); }
        };
    }

    void ApplySelectedSuggestion() {
        var sList = Part<ListBox>("suggestList");
        int idx = sList.SelectedIndex;
        if (idx < 0 || idx >= suggestItems.Count) return;
        var item = suggestItems[idx];
        string chosenName = Str(item, "name");
        string chosenWork = Str(item, "work");
        string chosenPersona = Str(item, "persona");
        string chosenTitle = Str(item, "userTitle");
        syncingUi = true;
        try {
            Part<TextBox>("charNameBox").Text = chosenName;
            var pBox = Part<TextBox>("charPersonaBox");
            if (!string.IsNullOrEmpty(chosenPersona) &&
                (string.IsNullOrWhiteSpace(pBox.Text) || pBox.Text.Trim() == lastAutoPersona)) {
                pBox.Text = chosenPersona;
                lastAutoPersona = chosenPersona;
            }
            var tBox = Part<TextBox>("userTitleBox");
            if (!string.IsNullOrEmpty(chosenTitle) &&
                (string.IsNullOrWhiteSpace(tBox.Text) || tBox.Text.Trim() == lastAutoTitle || tBox.Text.Trim() == "你")) {
                tBox.Text = chosenTitle;
                lastAutoTitle = chosenTitle;
            }
        } finally {
            syncingUi = false;
        }
        Part<Popup>("suggestPopup").IsOpen = false;
        string statusTip = string.IsNullOrEmpty(chosenWork) ? ("已选定角色：" + chosenName) : ("已选定角色：" + chosenName + "（" + chosenWork + "）");
        // 选定角色的同时自动保存设定并拉取一张人设图（开发者版 / VIP）
        RunAction(statusTip + "，正在搜索人设图...", new Dictionary<string, object> {
            { "action", "select_character" },
            { "product", currentProduct },
            { "role", currentRole },
            { "name", chosenName },
            { "work", chosenWork },
            { "persona", Part<TextBox>("charPersonaBox").Text.Trim() },
            { "userTitle", Part<TextBox>("userTitleBox").Text.Trim() },
        }, res => {
            ApplyState(res["state"] as Dictionary<string, object>);
            var pt = res["portrait"] as Dictionary<string, object>;
            if (pt != null && Convert.ToBoolean(pt["downloaded"]))
                SetStatus(statusTip + "，已自动获取人设图");
            else
                SetStatus(statusTip);
        });
    }

    List<Dictionary<string, object>> LocalFuzzyMatch(string query) {
        string q = query.ToLowerInvariant().Trim();
        var scored = new List<KeyValuePair<double, Dictionary<string, object>>>();
        foreach (var item in knownCharacters) {
            string nm = Str(item, "name");
            string wk = Str(item, "work");
            string al = Str(item, "aliases");
            string hay = (nm + " " + wk + " " + al).ToLowerInvariant();
            double sc = 0;
            if (nm.ToLowerInvariant() == q) sc = 1.0;
            else if (nm.ToLowerInvariant().Contains(q)) sc = 0.95;
            else if (al.ToLowerInvariant().Contains(q)) sc = 0.92;
            else if (wk.ToLowerInvariant().Contains(q)) sc = 0.85;
            else if (q.Length >= 2) {
                int hit = 0;
                foreach (char ch in q) if (hay.IndexOf(ch) >= 0) hit++;
                double ratio = (double)hit / q.Length;
                if (q.Length <= 2 && ratio >= 1.0) sc = 0.80;
                else if (q.Length > 2 && ratio >= 0.67) sc = 0.75 * ratio;
            }
            if (sc > 0) {
                var copy = new Dictionary<string, object>(item);
                copy["display"] = string.IsNullOrEmpty(wk) ? nm : (nm + "  ·  " + wk);
                scored.Add(new KeyValuePair<double, Dictionary<string, object>>(sc, copy));
            }
        }
        scored.Sort((a, b) => b.Key.CompareTo(a.Key));
        var list = new List<Dictionary<string, object>>();
        for (int i = 0; i < Math.Min(8, scored.Count); i++) list.Add(scored[i].Value);
        return list;
    }

    void RenderSuggestions(List<Dictionary<string, object>> items, bool keepClosedIfEmpty) {
        suggestItems.Clear();
        var sList = Part<ListBox>("suggestList");
        sList.Items.Clear();
        foreach (var it in items) {
            suggestItems.Add(it);
            var sp = new StackPanel();
            sp.Children.Add(new TextBlock { Text = Str(it, "display"), FontWeight = FontWeights.SemiBold, FontSize = 13, Foreground = new SolidColorBrush(Color.FromRgb(57, 45, 75)) });
            string desc = Str(it, "persona");
            if (!string.IsNullOrEmpty(desc))
                sp.Children.Add(new TextBlock { Text = desc, FontSize = 11, Foreground = new SolidColorBrush(Color.FromRgb(138, 116, 144)), TextTrimming = TextTrimming.CharacterEllipsis, MaxWidth = 380, Margin = new Thickness(0, 2, 0, 0) });
            sList.Items.Add(sp);
        }
        var pop = Part<Popup>("suggestPopup");
        if (suggestItems.Count > 0) pop.IsOpen = true;
        else if (keepClosedIfEmpty) pop.IsOpen = false;
    }

    List<Dictionary<string, object>> QueryBangumiDirect(string query) {
        var result = new List<Dictionary<string, object>>();
        try {
            ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
            var req = (HttpWebRequest)WebRequest.Create("https://api.bgm.tv/v0/search/characters?limit=6");
            req.Method = "POST";
            req.ContentType = "application/json; charset=utf-8";
            req.UserAgent = "StarlightPetStudio/1.0 (https://github.com/MiyamotoXC/pirsma-illya)";
            req.Timeout = req.ReadWriteTimeout = 4000;
            byte[] body = Encoding.UTF8.GetBytes(json.Serialize(new Dictionary<string, object> { { "keyword", query } }));
            using (var rs = req.GetRequestStream()) rs.Write(body, 0, body.Length);
            using (var resp = req.GetResponse())
            using (var sr = new StreamReader(resp.GetResponseStream(), Encoding.UTF8)) {
                var parsed = json.Deserialize<Dictionary<string, object>>(sr.ReadToEnd());
                foreach (Dictionary<string, object> item in ListObj(parsed, "data")) {
                    string rawName = Str(item, "name").Trim();
                    string cnName = "";
                    foreach (Dictionary<string, object> info in ListObj(item, "infobox")) {
                        if (Str(info, "key") == "简体中文名" && info.ContainsKey("value") && info["value"] is string) {
                            cnName = Convert.ToString(info["value"]).Trim();
                            break;
                        }
                    }
                    string name = string.IsNullOrEmpty(cnName) ? rawName : cnName;
                    if (string.IsNullOrEmpty(name)) continue;
                    string summary = Str(item, "summary").Replace("\r", " ").Replace("\n", " ").Trim();
                    if (summary.Length > 60) summary = summary.Substring(0, 60);
                    string sub = (rawName != name && !string.IsNullOrEmpty(rawName)) ? rawName : "Bangumi";
                    result.Add(new Dictionary<string, object> {
                        { "name", name },
                        { "work", sub == "Bangumi" ? "" : sub },
                        { "persona", summary },
                        { "source", "Bangumi" },
                        { "display", name + "  ·  " + sub },
                    });
                }
            }
        } catch (Exception) { }
        return result;
    }

    async void FetchOnlineSuggestions(string query, bool triggeredByButton) {
        if (string.IsNullOrWhiteSpace(query)) {
            Part<Popup>("suggestPopup").IsOpen = false;
            return;
        }
        int seq = ++suggestSeq;
        if (triggeredByButton) SetStatus("正在检索关联角色...");
        var onlineHits = await Task.Run(() => QueryBangumiDirect(query));
        if (seq != suggestSeq) return;

        // 合并本地命中与 Bangumi 在线命中并去重
        var merged = LocalFuzzyMatch(query);
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var m in merged) seen.Add(Str(m, "name"));
        foreach (var o in onlineHits) {
            string nm = Str(o, "name");
            if (seen.Add(nm) && merged.Count < 8) merged.Add(o);
        }

        // 只有输入框仍有焦点或由按钮触发时才更新弹出层
        if (triggeredByButton || Part<TextBox>("charNameBox").IsKeyboardFocused)
            RenderSuggestions(merged, true);

        if (triggeredByButton) {
            if (merged.Count > 0) {
                var first = merged[0];
                if (string.IsNullOrEmpty(Str(state, "portraitPath"))) {
                    RunAction("正在获取人设图...", new Dictionary<string, object> {
                        { "action", "select_character" },
                        { "product", currentProduct },
                        { "role", currentRole },
                        { "name", Str(first, "name") },
                        { "work", Str(first, "work") },
                        { "persona", string.IsNullOrWhiteSpace(Part<TextBox>("charPersonaBox").Text) ? Str(first, "persona") : Part<TextBox>("charPersonaBox").Text.Trim() },
                    }, r => {
                        ApplyState(r["state"] as Dictionary<string, object>);
                        var pt = r["portrait"] as Dictionary<string, object>;
                        SetStatus(pt != null && Convert.ToBoolean(pt["downloaded"]) ? "已自动获取人设图" : "已找到关联角色");
                    });
                } else {
                    SetStatus("找到 " + merged.Count + " 个关联角色，请从下拉列表选择");
                }
            } else {
                RunAction("正在搜索角色人设图...", new Dictionary<string, object> {
                    { "action", "select_character" },
                    { "product", currentProduct },
                    { "role", currentRole },
                    { "name", query },
                    { "persona", Part<TextBox>("charPersonaBox").Text.Trim() },
                }, r => {
                    ApplyState(r["state"] as Dictionary<string, object>);
                    var pt = r["portrait"] as Dictionary<string, object>;
                    SetStatus(pt != null && Convert.ToBoolean(pt["downloaded"]) ? "已自动获取人设图" : "未找到公开人设图，可手动上传形象");
                });
            }
        }
    }

    void OnNewProduct() {
        var dlg = new Window {
            Title = "新建作品", Width = 380, Height = 190, WindowStyle = WindowStyle.None,
            AllowsTransparency = true, Background = Brushes.Transparent,
            WindowStartupLocation = WindowStartupLocation.CenterOwner, Owner = win,
            FontFamily = new FontFamily("Microsoft YaHei UI"), FontSize = 14, Foreground = new SolidColorBrush(Color.FromRgb(57, 45, 75))
        };
        var input = new TextBox { Margin = new Thickness(0, 10, 0, 16) };
        var ok = new Button { Content = "创建", Style = (Style)win.FindResource("PrimaryBtn"), Margin = new Thickness(8, 0, 0, 0) };
        var cancel = new Button { Content = "取消" };
        ok.Click += (s, e) => { dlg.DialogResult = true; dlg.Close(); };
        cancel.Click += (s, e) => { dlg.DialogResult = false; dlg.Close(); };
        var btns = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        btns.Children.Add(cancel); btns.Children.Add(ok);
        var sp = new StackPanel { Margin = new Thickness(20) };
        sp.Children.Add(new TextBlock { Text = "输入新桌宠作品名称", FontWeight = FontWeights.SemiBold, FontSize = 16 });
        sp.Children.Add(input); sp.Children.Add(btns);
        dlg.Content = new Border {
            Margin = new Thickness(10), CornerRadius = new CornerRadius(18), Background = Brushes.White,
            BorderBrush = new SolidColorBrush(Color.FromRgb(229, 214, 229)), BorderThickness = new Thickness(1), Child = sp,
            Effect = new System.Windows.Media.Effects.DropShadowEffect { BlurRadius = 16, ShadowDepth = 2, Opacity = 0.25 }
        };
        if (dlg.ShowDialog() != true) return;
        string name = input.Text.Trim();
        if (string.IsNullOrEmpty(name)) return;
        RunAction("正在创建作品...", new Dictionary<string, object> { { "action", "create_product" }, { "name", name } }, data => {
            currentProduct = Str(data, "product");
            currentRole = Str(data, "role");
            ApplyState(data);
            SetStatus("已创建作品：" + currentProduct);
        });
    }

    void OpenEnvFile() {
        string envPath = Path.Combine(projectRoot, ".env");
        string examplePath = Path.Combine(projectRoot, ".env.example");
        if (!File.Exists(envPath) && File.Exists(examplePath)) File.Copy(examplePath, envPath);
        if (!File.Exists(envPath)) File.WriteAllText(envPath, "PET_USE_API=0\r\nPET_API_ENDPOINT=\r\nPET_API_MODEL=\r\nPET_API_KEY=\r\n", Encoding.UTF8);
        Process.Start(new ProcessStartInfo("notepad.exe", "\"" + envPath + "\"") { UseShellExecute = true });
        SetStatus("修改 .env 中 PET_USE_API=1 可接入云端 API，保存后直接生效");
    }

    void OnLaunchPet() {
        if (state == null || !(state.ContainsKey("published") && Convert.ToBoolean(state["published"]))) {
            Info("当前作品尚未发布，请先在「角色」页点击「生成并发布桌宠」。");
            return;
        }
        string exe = Str(state, "exePath");
        if (!File.Exists(exe)) { Info("未找到桌宠程序：" + exe); return; }
        Process.Start(new ProcessStartInfo(exe) { UseShellExecute = true });
        SetStatus("已启动：" + currentProduct);
    }

    void OpenVipDialog() {
        var cfg = state != null ? state["onlineConfig"] as Dictionary<string, object> : null;
        var dlg = new Window {
            Title = IsUserEdition ? "VIP 版" : "云端模型配置",
            Width = IsUserEdition ? 560 : 480,
            SizeToContent = SizeToContent.Height,
            WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = Brushes.Transparent,
            WindowStartupLocation = WindowStartupLocation.CenterOwner, Owner = win,
            FontFamily = new FontFamily("Microsoft YaHei UI"), FontSize = 14, Foreground = new SolidColorBrush(Color.FromRgb(57, 45, 75))
        };

        var rootPanel = new StackPanel { Margin = new Thickness(22) };
        var head = new DockPanel { Margin = new Thickness(0, 0, 0, 14) };
        var xBtn = new Button { Content = "×", Padding = new Thickness(0), Width = 30, Height = 30, FontSize = 18 };
        DockPanel.SetDock(xBtn, Dock.Right);
        xBtn.Click += (s, e) => dlg.Close();
        head.Children.Add(xBtn);
        head.Children.Add(new TextBlock { Text = IsUserEdition ? "免费版与 VIP 版" : "云端模型接口", FontSize = 20, FontWeight = FontWeights.Bold, VerticalAlignment = VerticalAlignment.Center });
        rootPanel.Children.Add(head);

        if (IsUserEdition) {
            var compare = new System.Windows.Controls.Primitives.UniformGrid { Rows = 1, Margin = new Thickness(0, 0, 0, 14) };
            compare.Children.Add(BuildTierCard("免费版（默认）", "#FFFFFF", "#E6D7E5", "#1E7B53",
                new[] { "免注册离线使用", "支持搜索角色名与原设", "自行上传本地形象与音频", "默认基础动作 + 10 个特殊动作" }, new Thickness(0, 0, 6, 0)));
            compare.Children.Add(BuildTierCard("VIP 版", "#FFF8EC", "#E89B25", "#B06808",
                new[] { "包含免费版全部功能", "按描述智能搜图（最多 99 张）", "按描述自动搜索音源", "云端大模型定制人设与流畅动作" }, new Thickness(6, 0, 0, 0)));
            rootPanel.Children.Add(compare);
        }

        var enabledChk = new CheckBox { Content = "启用云端大模型接口", IsChecked = cfg != null && Convert.ToBoolean(cfg["enabled"]), Margin = new Thickness(0, 0, 0, 12) };
        var urlBox = new TextBox { Text = Str(cfg, "endpoint"), Margin = new Thickness(0, 4, 0, 10) };
        var modelBox = new TextBox { Text = Str(cfg, "model"), Margin = new Thickness(0, 4, 0, 10) };
        var keyBox = new TextBox { Text = Str(cfg, "api_key"), Margin = new Thickness(0, 4, 0, 14) };

        rootPanel.Children.Add(enabledChk);
        rootPanel.Children.Add(new TextBlock { Text = "HTTPS 接口地址", FontSize = 12, Foreground = new SolidColorBrush(Color.FromRgb(122, 101, 130)) });
        rootPanel.Children.Add(urlBox);
        rootPanel.Children.Add(new TextBlock { Text = "模型名称", FontSize = 12, Foreground = new SolidColorBrush(Color.FromRgb(122, 101, 130)) });
        rootPanel.Children.Add(modelBox);
        rootPanel.Children.Add(new TextBlock { Text = "API Key", FontSize = 12, Foreground = new SolidColorBrush(Color.FromRgb(122, 101, 130)) });
        rootPanel.Children.Add(keyBox);

        var btns = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        var testBtn = new Button { Content = "测试连接", Margin = new Thickness(0, 0, 8, 0) };
        var saveBtn = new Button { Content = "保存", Style = (Style)win.FindResource("VipBtn") };
        testBtn.Click += (s, e) => RunAction("测试连接中...", new Dictionary<string, object> { { "action", "test_online" } }, r => Info("接口连接正常"));
        saveBtn.Click += (s, e) => RunAction("保存配置...", new Dictionary<string, object> {
            { "action", "save_online" },
            { "product", currentProduct },
            { "role", currentRole },
            { "enabled", enabledChk.IsChecked == true },
            { "endpoint", urlBox.Text.Trim() },
            { "model", modelBox.Text.Trim() },
            { "api_key", keyBox.Text.Trim() },
        }, data => { ApplyState(data); dlg.Close(); SetStatus("云端模型配置已更新"); });
        btns.Children.Add(testBtn); btns.Children.Add(saveBtn);
        rootPanel.Children.Add(btns);

        dlg.Content = new Border {
            Margin = new Thickness(12), CornerRadius = new CornerRadius(20), Background = new SolidColorBrush(Color.FromRgb(252, 250, 254)),
            BorderBrush = new SolidColorBrush(Color.FromRgb(229, 214, 229)), BorderThickness = new Thickness(1), Child = rootPanel,
            Effect = new System.Windows.Media.Effects.DropShadowEffect { BlurRadius = 18, ShadowDepth = 3, Opacity = 0.28 }
        };
        dlg.ShowDialog();
    }

    static Border BuildTierCard(string title, string bgHex, string bdHex, string titleHex, string[] items, Thickness margin) {
        var sp = new StackPanel();
        sp.Children.Add(new TextBlock { Text = title, FontWeight = FontWeights.Bold, FontSize = 14, Foreground = (Brush)new BrushConverter().ConvertFromString(titleHex), Margin = new Thickness(0, 0, 0, 6) });
        foreach (string it in items)
            sp.Children.Add(new TextBlock { Text = "· " + it, FontSize = 12, Foreground = new SolidColorBrush(Color.FromRgb(85, 65, 95)), Margin = new Thickness(0, 2, 0, 2) });
        return new Border {
            Margin = margin, Padding = new Thickness(12, 10, 12, 10), CornerRadius = new CornerRadius(12),
            Background = (Brush)new BrushConverter().ConvertFromString(bgHex),
            BorderBrush = (Brush)new BrushConverter().ConvertFromString(bdHex),
            BorderThickness = new Thickness(1), Child = sp
        };
    }

    void ApplyState(Dictionary<string, object> data) {
        if (data == null) return;
        state = data;
        syncingUi = true;
        try {
            currentProduct = Str(data, "product");
            currentRole = Str(data, "role");
            win.Title = "万理一空的魔术工坊 · " + currentProduct;

            // 缓存常用角色索引，用于输入时零延迟模糊联想
            if (knownCharacters.Count == 0) {
                foreach (Dictionary<string, object> kc in ListObj(data, "knownCharacters"))
                    knownCharacters.Add(kc);
            }

            // 作品列表
            var pBox = Part<ComboBox>("productBox");
            pBox.Items.Clear();
            foreach (var p in ListObj(data, "products")) pBox.Items.Add(Convert.ToString(p));
            pBox.SelectedItem = currentProduct;

            // 魔伊多角色切换
            roleItems.Clear();
            var tBox = Part<ComboBox>("teamRoleBox");
            tBox.Items.Clear();
            foreach (Dictionary<string, object> r in ListObj(data, "roles")) {
                roleItems.Add(r);
                tBox.Items.Add(Str(r, "label"));
            }
            bool showTeam = roleItems.Count > 1;
            tBox.Visibility = showTeam ? Visibility.Visible : Visibility.Collapsed;
            int rIdx = roleItems.FindIndex(r => Str(r, "id") == currentRole);
            if (rIdx >= 0) tBox.SelectedIndex = rIdx;

            // 版本与引擎标签
            bool apiOn = IsOnlineEnabled();
            if (IsUserEdition) {
                Part<TextBlock>("editionText").Text = apiOn ? "VIP 版" : "免费版";
            } else {
                Part<TextBlock>("editionText").Text = apiOn ? "开发版 · API" : "开发版 · 本地";
            }
            Part<Border>("editionPill").Background = (Brush)new BrushConverter().ConvertFromString(apiOn ? "#FFF3DF" : "#DDF4E9");
            Part<TextBlock>("editionText").Foreground = (Brush)new BrushConverter().ConvertFromString(apiOn ? "#B06808" : "#1E7B53");

            // 角色页
            Part<TextBox>("charNameBox").Text = Str(data, "name");
            Part<TextBox>("charPersonaBox").Text = Str(data, "persona");
            Part<TextBox>("userTitleBox").Text = Str(data, "userTitle");
            string artRel = Str(data, "portraitRel");
            string artPath = Str(data, "portraitPath");
            ShowImage(Part<Image>("rolePreview"), Part<TextBlock>("roleEmptyArt"), artPath);
            // 仅在切换作品/角色或尚无有效预览图时同步左侧形象舞台，避免打断刚生成的待确认预览
            if (string.IsNullOrEmpty(artStagePath) || !File.Exists(artStagePath) || !artStagePath.StartsWith(Str(data, "productDir"), StringComparison.OrdinalIgnoreCase)) {
                SetArtPreview(artRel, artPath, GuessArtMode(Path.GetFileName(artPath)), true);
            }
            SetAvatar(artPath);

            // 概览统计
            Part<TextBlock>("statProduct").Text = currentProduct;
            Part<TextBlock>("statArt").Text = string.IsNullOrEmpty(artPath) ? "未设置" : "已就绪";
            var linesArr = ListObj(data, "lines");
            int greetCnt = data.ContainsKey("greetingCount") ? Convert.ToInt32(data["greetingCount"]) : 0;
            Part<TextBlock>("statLines").Text = greetCnt > 0 ? (linesArr.Count + " + " + greetCnt + " 问候") : (linesArr.Count + " 条");
            int cmCount = Convert.ToInt32(data["customMotionCount"]);
            int cmLimit = Convert.ToInt32(data["customMotionLimit"]);
            Part<TextBlock>("statMotions").Text = IsUserEdition ? (cmCount + " / " + cmLimit) : (cmCount + " 个");

            // 作品主题风格与图标预览
            themeItems.Clear();
            var thBox = Part<ComboBox>("themeBox");
            thBox.Items.Clear();
            var curTheme = data.ContainsKey("theme") ? data["theme"] as Dictionary<string, object> : null;
            string curTid = Str(curTheme, "id");
            int selThemeIdx = 0;
            foreach (Dictionary<string, object> th in ListObj(data, "themes")) {
                if (Str(th, "id") == curTid) selThemeIdx = themeItems.Count;
                themeItems.Add(th);
                thBox.Items.Add(Str(th, "label"));
            }
            if (themeItems.Count > 0) thBox.SelectedIndex = selThemeIdx;
            ApplyStudioThemePreview(curTheme);
            ShowIconPreview(Str(data, "iconPath"));

            // 形象列表
            imageItems.Clear();
            var iList = Part<ListBox>("imageList");
            iList.Items.Clear();
            foreach (Dictionary<string, object> im in ListObj(data, "images")) {
                imageItems.Add(im);
                iList.Items.Add(Str(im, "name"));
            }

            // 语音情感选项与参考音频
            var eBox = Part<ComboBox>("emotionBox");
            if (eBox.Items.Count == 0) {
                foreach (var em in ListObj(data, "emotions")) eBox.Items.Add(Convert.ToString(em));
                eBox.SelectedIndex = 0;
            }
            if (string.IsNullOrWhiteSpace(Part<TextBox>("refAudioBox").Text))
                Part<TextBox>("refAudioBox").Text = Str(data, "refAudio");

            lineItems.Clear();
            var vBox = Part<ListBox>("voiceListBox");
            int prevVoice = vBox.SelectedIndex;
            vBox.Items.Clear();
            foreach (Dictionary<string, object> ln in linesArr) {
                lineItems.Add(ln);
                int r = Convert.ToInt32(ln["rating"]);
                string rTag = r > 0 ? (r + "分") : "未评";
                vBox.Items.Add("[" + rTag + "] [" + Str(ln, "emotion") + "] " + Str(ln, "text"));
            }
            if (lineItems.Count > 0) {
                vBox.SelectedIndex = prevVoice >= 0 && prevVoice < lineItems.Count ? prevVoice : 0;
                OnSelectVoiceLine();
            }

            // 动作页
            var wrap = Part<WrapPanel>("basicMotionWrap");
            wrap.Children.Clear();
            foreach (var bm in ListObj(data, "basicMotions")) {
                wrap.Children.Add(new Border {
                    CornerRadius = new CornerRadius(10), Background = new SolidColorBrush(Color.FromRgb(244, 236, 244)),
                    Padding = new Thickness(14, 6, 14, 6), Margin = new Thickness(0, 0, 8, 6),
                    Child = new TextBlock { Text = Convert.ToString(bm), FontWeight = FontWeights.SemiBold, Foreground = new SolidColorBrush(Color.FromRgb(114, 69, 110)) }
                });
            }
            motionItems.Clear();
            var mBox = Part<ComboBox>("motionListBox");
            mBox.Items.Clear();
            foreach (Dictionary<string, object> m in ListObj(data, "motions")) {
                motionItems.Add(m);
                string prefix = Convert.ToBoolean(m["is_custom"]) ? "[特殊] " : "[默认] ";
                mBox.Items.Add(prefix + Str(m, "label") + " (" + m["seconds"] + "秒)");
            }
            if (motionItems.Count > 0) mBox.SelectedIndex = motionItems.Count - 1;
            if (IsUserEdition) Part<TextBlock>("motionQuotaText").Text = "特殊动作：" + cmCount + " / " + cmLimit;
        } finally {
            syncingUi = false;
        }
    }

    void OnSelectVoiceLine() {
        var sel = SelectedVoiceIndices();
        if (sel.Count == 0) return;
        var ln = lineItems[sel[0]];
        Part<TextBox>("subtitleBox").Text = Str(ln, "text");
        Part<TextBox>("japaneseBox").Text = Str(ln, "japanese");
        Part<TextBox>("toneNoteBox").Text = Str(ln, "toneNote");
        Part<TextBox>("reviewNoteBox").Text = Str(ln, "reviewNote");
        string sc = Str(ln, "scene");
        for (int i = 0; i < ScenePairs.GetLength(0); i++) {
            if (ScenePairs[i, 0] == sc) { Part<ComboBox>("sceneBox").SelectedIndex = i; break; }
        }
        Part<ComboBox>("emotionBox").SelectedItem = Str(ln, "emotion");
        int rating = Convert.ToInt32(ln["rating"]);
        Part<ComboBox>("ratingBox").SelectedIndex = rating >= 1 && rating <= 5 ? (5 - rating) : 0;
    }

    static string GuessArtMode(string name) {
        if (string.IsNullOrEmpty(name)) return "raw";
        if (name.IndexOf("Q版", StringComparison.OrdinalIgnoreCase) >= 0 || name.IndexOf("chibi", StringComparison.OrdinalIgnoreCase) >= 0) return "chibi";
        if (name.IndexOf("提取立绘", StringComparison.OrdinalIgnoreCase) >= 0 || name.IndexOf("透明立绘", StringComparison.OrdinalIgnoreCase) >= 0) return "extracted";
        return "raw";
    }

    void SetArtPreview(string rel, string fullPath, string mode, bool updateOrigin) {
        artStageFile = rel ?? "";
        artStagePath = fullPath ?? "";
        artStageMode = mode ?? "raw";
        if (updateOrigin) {
            artOriginFile = artStageFile;
            artOriginPath = artStagePath;
        }
        ShowImage(Part<Image>("artPreview"), Part<TextBlock>("artEmptyText"), artStagePath);
        var badge = Part<Border>("artStageBadge");
        var badgeText = Part<TextBlock>("artStageText");
        if (string.IsNullOrEmpty(artStagePath) || !File.Exists(artStagePath)) {
            badge.Visibility = Visibility.Collapsed;
        } else {
            badge.Visibility = Visibility.Visible;
            var conv = new BrushConverter();
            if (artStageMode == "chibi") {
                badgeText.Text = "Q 版";
                badge.Background = (Brush)conv.ConvertFromString("#FCE3EE");
                badgeText.Foreground = (Brush)conv.ConvertFromString("#B62E6C");
            } else if (artStageMode == "extracted") {
                badgeText.Text = "已提取";
                badge.Background = (Brush)conv.ConvertFromString("#DFF5EA");
                badgeText.Foreground = (Brush)conv.ConvertFromString("#1D7A52");
            } else {
                badgeText.Text = "原图";
                badge.Background = (Brush)conv.ConvertFromString("#EFE6F2");
                badgeText.Foreground = (Brush)conv.ConvertFromString("#6D4B74");
            }
        }
        bool canReset = !string.IsNullOrEmpty(artOriginFile) && !string.IsNullOrEmpty(artStageFile) && artOriginFile != artStageFile && File.Exists(artOriginPath);
        Part<Button>("resetArtBtn").IsEnabled = canReset;
    }

    void SelectImageByRel(string rel) {
        if (string.IsNullOrEmpty(rel)) return;
        var iList = Part<ListBox>("imageList");
        for (int i = 0; i < imageItems.Count; i++) {
            if (string.Equals(Str(imageItems[i], "file"), rel, StringComparison.OrdinalIgnoreCase)) {
                syncingUi = true;
                try { iList.SelectedIndex = i; iList.ScrollIntoView(iList.Items[i]); } finally { syncingUi = false; }
                break;
            }
        }
    }

    List<int> SelectedImageIndices() {
        var list = Part<ListBox>("imageList");
        var indices = new List<int>();
        for (int i = 0; i < list.Items.Count; i++) {
            var lbi = list.ItemContainerGenerator.ContainerFromIndex(i) as ListBoxItem;
            if (lbi != null && lbi.IsSelected) indices.Add(i);
        }
        if (indices.Count == 0 && list.SelectedIndex >= 0 && list.SelectedIndex < imageItems.Count)
            indices.Add(list.SelectedIndex);
        return indices;
    }

    List<int> SelectedVoiceIndices() {
        var list = Part<ListBox>("voiceListBox");
        var indices = new List<int>();
        for (int i = 0; i < list.Items.Count; i++) {
            var lbi = list.ItemContainerGenerator.ContainerFromIndex(i) as ListBoxItem;
            if (lbi != null && lbi.IsSelected) indices.Add(i);
        }
        if (indices.Count == 0 && list.SelectedIndex >= 0 && list.SelectedIndex < lineItems.Count)
            indices.Add(list.SelectedIndex);
        return indices;
    }

    void OpenArtViewer() {
        string path = !string.IsNullOrEmpty(artStagePath) && File.Exists(artStagePath) ? artStagePath : null;
        if (path == null) {
            var sel = SelectedImageIndices();
            if (sel.Count > 0) path = Str(imageItems[sel[0]], "path");
        }
        if (string.IsNullOrEmpty(path) || !File.Exists(path)) { Info("请先上传或选择一张图片"); return; }
        Process.Start(new ProcessStartInfo(path) { UseShellExecute = true });
    }

    void RenderImageCandidates(ArrayList list) {
        int seq = ++candidateRenderSeq;
        candidateItems.Clear();
        selectedCandidateUrls.Clear();
        candidateCardBorders.Clear();
        candidateCheckBadges.Clear();
        var wrap = Part<WrapPanel>("imgCandidateWrap");
        wrap.Children.Clear();
        var panel = Part<StackPanel>("imgCandidatePanel");
        if (list == null || list.Count == 0) {
            panel.Visibility = Visibility.Collapsed;
            return;
        }
        panel.Visibility = Visibility.Visible;
        foreach (Dictionary<string, object> item in list) {
            string url = Str(item, "url");
            string previewUrl = Str(item, "previewUrl");
            string srcLabel = Str(item, "source");
            if (string.IsNullOrEmpty(url)) continue;
            candidateItems.Add(item);

            var img = new Image { Stretch = Stretch.Uniform, Margin = new Thickness(4) };
            var loadingText = new TextBlock { Text = "加载中", FontSize = 11, Foreground = new SolidColorBrush(Color.FromRgb(165, 143, 164)), HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center };
            var checkMark = new TextBlock { Text = "✓", FontSize = 11, FontWeight = FontWeights.Bold, Foreground = Brushes.White, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center };
            var badge = new Border {
                Width = 20, Height = 20, CornerRadius = new CornerRadius(10),
                Background = new SolidColorBrush(Color.FromArgb(140, 255, 255, 255)),
                BorderBrush = new SolidColorBrush(Color.FromRgb(200, 175, 200)), BorderThickness = new Thickness(1.2),
                HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Top, Margin = new Thickness(5),
                Child = checkMark,
            };
            checkMark.Visibility = Visibility.Collapsed;

            var grid = new Grid();
            grid.Children.Add(loadingText);
            grid.Children.Add(img);
            grid.Children.Add(badge);

            var card = new Border {
                Width = 104, Height = 128, Margin = new Thickness(0, 0, 8, 8), CornerRadius = new CornerRadius(11),
                Background = new SolidColorBrush(Color.FromRgb(250, 244, 250)),
                BorderBrush = new SolidColorBrush(Color.FromRgb(233, 220, 234)), BorderThickness = new Thickness(1.5),
                Cursor = Cursors.Hand, ToolTip = srcLabel + "（点击勾选下载，右键浏览器查看原图）",
                Child = grid,
            };
            var ctx = new ContextMenu();
            var openItem = new MenuItem { Header = "浏览器查看原图" };
            openItem.Click += (s, e) => { try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); } catch (Exception) { } };
            ctx.Items.Add(openItem);
            card.ContextMenu = ctx;
            card.MouseLeftButtonUp += (s, e) => {
                if (selectedCandidateUrls.Contains(url)) selectedCandidateUrls.Remove(url);
                else selectedCandidateUrls.Add(url);
                UpdateCandidateCardStyles();
            };

            candidateCardBorders[url] = card;
            candidateCheckBadges[url] = badge;
            wrap.Children.Add(card);
            LoadRemoteThumbnailAsync(previewUrl, img, loadingText, seq);
        }
        UpdateCandidateCardStyles();
    }

    async void LoadRemoteThumbnailAsync(string url, Image target, TextBlock placeholder, int seq) {
        if (string.IsNullOrEmpty(url)) return;
        byte[] data = await Task.Run(() => {
            try {
                ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
                var req = (HttpWebRequest)WebRequest.Create(url);
                req.UserAgent = "StarlightPetStudio/1.0";
                req.Timeout = req.ReadWriteTimeout = 10000;
                using (var resp = req.GetResponse())
                using (var stream = resp.GetResponseStream())
                using (var ms = new MemoryStream()) {
                    stream.CopyTo(ms);
                    return ms.ToArray();
                }
            } catch (Exception) { return null; }
        });
        if (seq != candidateRenderSeq || data == null || data.Length == 0) return;
        try {
            var bmp = new BitmapImage();
            bmp.BeginInit();
            bmp.CacheOption = BitmapCacheOption.OnLoad;
            bmp.DecodePixelWidth = 180;
            bmp.StreamSource = new MemoryStream(data);
            bmp.EndInit();
            bmp.Freeze();
            target.Source = bmp;
            placeholder.Visibility = Visibility.Collapsed;
        } catch (Exception) {
            placeholder.Text = "预览失败";
        }
    }

    void UpdateCandidateCardStyles() {
        var accent = new SolidColorBrush(Color.FromRgb(200, 58, 119));
        var normalBd = new SolidColorBrush(Color.FromRgb(233, 220, 234));
        var normalBadgeBg = new SolidColorBrush(Color.FromArgb(150, 255, 255, 255));
        var normalBadgeBd = new SolidColorBrush(Color.FromRgb(200, 175, 200));
        foreach (var kv in candidateCardBorders) {
            bool sel = selectedCandidateUrls.Contains(kv.Key);
            kv.Value.BorderBrush = sel ? accent : normalBd;
            kv.Value.BorderThickness = new Thickness(sel ? 2.4 : 1.5);
            Border badge;
            if (candidateCheckBadges.TryGetValue(kv.Key, out badge)) {
                badge.Background = sel ? accent : normalBadgeBg;
                badge.BorderBrush = sel ? accent : normalBadgeBd;
                var mark = badge.Child as TextBlock;
                if (mark != null) mark.Visibility = sel ? Visibility.Visible : Visibility.Collapsed;
            }
        }
        Part<TextBlock>("imgCandidateSummary").Text = "找到 " + candidateItems.Count + " 张预览图 · 已选 " + selectedCandidateUrls.Count + " 张";
    }

    void DeleteSelectedImages() {
        var sel = SelectedImageIndices();
        if (sel.Count == 0) { Info("请先选择要删除的图片素材"); return; }
        var files = new List<string>();
        foreach (int idx in sel) if (idx >= 0 && idx < imageItems.Count) files.Add(Str(imageItems[idx], "file"));
        if (files.Count == 0) return;
        if (!ConfirmDialog("删除图片素材", "确认从本作品素材库中删除选中的 " + files.Count + " 张图片吗？此操作不可恢复。", "确认删除"))
            return;
        if (files.Contains(artStageFile)) SetArtPreview("", "", "raw", true);
        RunAction("正在删除选中的图片素材...", new Dictionary<string, object> {
            { "action", "delete_images" },
            { "product", currentProduct },
            { "role", currentRole },
            { "files", files.ToArray() },
        }, res => {
            ApplyState(res["state"] as Dictionary<string, object>);
            SetStatus("已删除 " + res["removed"] + " 张图片素材");
        });
    }

    void PlaySelectedVoice() {
        var sel = SelectedVoiceIndices();
        if (sel.Count == 0) { Info("请先选择一条台词"); return; }
        string wav = Str(lineItems[sel[0]], "audioPath");
        if (!File.Exists(wav)) { Info("未找到音频文件"); return; }
        if (soundPlayer != null) { soundPlayer.Stop(); soundPlayer.Dispose(); soundPlayer = null; }
        soundPlayer = new SoundPlayer(wav);
        soundPlayer.Play();
    }

    void DeleteSelectedVoices() {
        var sel = SelectedVoiceIndices();
        if (sel.Count == 0) { Info("请先选择要删除的台词"); return; }
        var ids = new List<string>();
        foreach (int idx in sel) if (idx >= 0 && idx < lineItems.Count) ids.Add(Str(lineItems[idx], "id"));
        if (ids.Count == 0) return;
        if (!ConfirmDialog("删除语音台词", "确认删除选中的 " + ids.Count + " 条台词及对应音频吗？此操作不可恢复。", "确认删除"))
            return;
        if (soundPlayer != null) { soundPlayer.Stop(); soundPlayer.Dispose(); soundPlayer = null; }
        RunAction("正在删除选中的台词...", new Dictionary<string, object> {
            { "action", "delete_voices" },
            { "product", currentProduct },
            { "role", currentRole },
            { "lineIds", ids.ToArray() },
        }, res => {
            ApplyState(res["state"] as Dictionary<string, object>);
            SetStatus("已删除 " + res["removed"] + " 条台词");
        });
    }

    bool ConfirmDialog(string title, string message, string confirmLabel) {
        var dlg = new Window {
            Title = title, Width = 400, SizeToContent = SizeToContent.Height,
            WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = Brushes.Transparent,
            WindowStartupLocation = WindowStartupLocation.CenterOwner, Owner = win,
            FontFamily = new FontFamily("Microsoft YaHei UI"), FontSize = 14, Foreground = new SolidColorBrush(Color.FromRgb(57, 45, 75))
        };
        var ok = new Button { Content = confirmLabel, Style = (Style)win.FindResource("PrimaryBtn"), Margin = new Thickness(8, 0, 0, 0) };
        var cancel = new Button { Content = "取消" };
        ok.Click += (s, e) => { dlg.DialogResult = true; dlg.Close(); };
        cancel.Click += (s, e) => { dlg.DialogResult = false; dlg.Close(); };
        var btns = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 18, 0, 0) };
        btns.Children.Add(cancel); btns.Children.Add(ok);
        var sp = new StackPanel { Margin = new Thickness(22, 20, 22, 20) };
        sp.Children.Add(new TextBlock { Text = title, FontWeight = FontWeights.Bold, FontSize = 16 });
        sp.Children.Add(new TextBlock { Text = message, TextWrapping = TextWrapping.Wrap, Foreground = new SolidColorBrush(Color.FromRgb(106, 86, 118)), Margin = new Thickness(0, 10, 0, 0), LineHeight = 22 });
        sp.Children.Add(btns);
        dlg.Content = new Border {
            Margin = new Thickness(12), CornerRadius = new CornerRadius(18), Background = Brushes.White,
            BorderBrush = new SolidColorBrush(Color.FromRgb(229, 214, 229)), BorderThickness = new Thickness(1), Child = sp,
            Effect = new System.Windows.Media.Effects.DropShadowEffect { BlurRadius = 18, ShadowDepth = 3, Opacity = 0.28 }
        };
        return dlg.ShowDialog() == true;
    }

    string SelectedSceneId() {
        int idx = Part<ComboBox>("sceneBox").SelectedIndex;
        return idx >= 0 && idx < ScenePairs.GetLength(0) ? ScenePairs[idx, 0] : "custom";
    }

    bool IsOnlineEnabled() {
        var st = state != null ? state["onlineStatus"] as Dictionary<string, object> : null;
        return st != null && Convert.ToBoolean(st["enabled"]) && Convert.ToBoolean(st["configured"]) && Convert.ToBoolean(st["key_present"]);
    }

    void SetAvatar(string path) {
        var brush = Part<ImageBrush>("sideAvatar");
        if (string.IsNullOrEmpty(path) || !File.Exists(path)) { brush.ImageSource = null; return; }
        brush.ImageSource = LoadBitmap(path);
    }

    static void ShowImage(Image img, TextBlock emptyLabel, string path) {
        if (string.IsNullOrEmpty(path) || !File.Exists(path)) {
            img.Source = null;
            emptyLabel.Visibility = Visibility.Visible;
            return;
        }
        img.Source = LoadBitmap(path);
        emptyLabel.Visibility = Visibility.Collapsed;
    }

    static BitmapImage LoadBitmap(string path) {
        byte[] bytes = File.ReadAllBytes(path);
        var bmp = new BitmapImage();
        bmp.BeginInit();
        bmp.CacheOption = BitmapCacheOption.OnLoad;
        bmp.DecodePixelHeight = 360;
        bmp.StreamSource = new MemoryStream(bytes);
        bmp.EndInit();
        bmp.Freeze();
        return bmp;
    }

    void ApplyStudioThemePreview(Dictionary<string, object> th) {
        if (th == null) return;
        try {
            var conv = new BrushConverter();
            Part<Border>("themeSwatch").Background = (Brush)conv.ConvertFromString(Str(th, "accent"));
            Part<TextBlock>("themeLabelText").Text = string.IsNullOrEmpty(Str(th, "label")) ? "自定义主题" : Str(th, "label");
            var grad = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(0.5, 1) };
            grad.GradientStops.Add(new GradientStop((Color)ColorConverter.ConvertFromString(Str(th, "grad1")), 0));
            grad.GradientStops.Add(new GradientStop((Color)ColorConverter.ConvertFromString(Str(th, "grad2")), 0.54));
            grad.GradientStops.Add(new GradientStop((Color)ColorConverter.ConvertFromString(Str(th, "grad3")), 1));
            Part<Border>("studioSidebarBg").Background = grad;

            var pGrad = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(1, 1) };
            pGrad.GradientStops.Add(new GradientStop((Color)ColorConverter.ConvertFromString(Str(th, "grad1")), 0));
            pGrad.GradientStops.Add(new GradientStop((Color)ColorConverter.ConvertFromString(Str(th, "grad2")), 0.54));
            pGrad.GradientStops.Add(new GradientStop((Color)ColorConverter.ConvertFromString(Str(th, "grad3")), 1));
            Part<Border>("bubblePreviewCanvas").Background = pGrad;

            Part<TextBox>("bubbleBgBox").Text = Str(th, "bubbleBg");
            Part<TextBox>("bubbleBorderBox").Text = Str(th, "bubbleBorder");
            Part<TextBox>("bubbleTextBox").Text = Str(th, "text");
            Part<Slider>("bubbleRadiusSlider").Value = th.ContainsKey("bubbleRadius") ? Convert.ToDouble(th["bubbleRadius"]) : 14;
            Part<Slider>("bubbleOpacitySlider").Value = Math.Round((th.ContainsKey("bubbleOpacity") ? Convert.ToDouble(th["bubbleOpacity"]) : 0.96) * 100);
            Part<Slider>("bubbleFontSlider").Value = th.ContainsKey("bubbleFontSize") ? Convert.ToDouble(th["bubbleFontSize"]) : 13;
            Part<CheckBox>("bubbleShadowChk").IsChecked = !th.ContainsKey("bubbleShadow") || Convert.ToBoolean(th["bubbleShadow"]);

            string title = Str(state, "userTitle");
            string sample = (string.IsNullOrEmpty(title) ? "你" : title) + "，今天也由我陪着你呀！";
            Part<TextBlock>("bubblePreviewText").Text = sample;
            RefreshLiveBubblePreview();
        } catch (Exception) { }
    }

    void RefreshLiveBubblePreview() {
        try {
            double rad = Math.Round(Part<Slider>("bubbleRadiusSlider").Value);
            double opPct = Math.Round(Part<Slider>("bubbleOpacitySlider").Value);
            double fs = Math.Round(Part<Slider>("bubbleFontSlider").Value);
            bool shadow = Part<CheckBox>("bubbleShadowChk").IsChecked == true;
            Part<TextBlock>("bubbleRadiusVal").Text = rad.ToString("0");
            Part<TextBlock>("bubbleOpacityVal").Text = opPct.ToString("0") + "%";
            Part<TextBlock>("bubbleFontVal").Text = fs.ToString("0");

            var box = Part<Border>("bubblePreviewBox");
            var tb = Part<TextBlock>("bubblePreviewText");
            box.CornerRadius = new CornerRadius(rad);
            tb.FontSize = fs;

            Color bg = TryParseHex(Part<TextBox>("bubbleBgBox").Text.Trim(), Color.FromRgb(255, 248, 251));
            Color bd = TryParseHex(Part<TextBox>("bubbleBorderBox").Text.Trim(), Color.FromRgb(222, 171, 194));
            Color fg = TryParseHex(Part<TextBox>("bubbleTextBox").Text.Trim(), Color.FromRgb(94, 53, 78));
            box.Background = new SolidColorBrush(Color.FromArgb((byte)Math.Round(opPct / 100.0 * 255), bg.R, bg.G, bg.B));
            box.BorderBrush = new SolidColorBrush(bd);
            tb.Foreground = new SolidColorBrush(fg);
            box.Effect = shadow ? new System.Windows.Media.Effects.DropShadowEffect { BlurRadius = 10, ShadowDepth = 2, Opacity = 0.16, Color = Color.FromRgb(65, 42, 78) } : null;
        } catch (Exception) { }
    }

    static Color TryParseHex(string hex, Color fallback) {
        try { return (Color)ColorConverter.ConvertFromString(hex); } catch (Exception) { return fallback; }
    }

    void ShowIconPreview(string icoPath) {
        var img = Part<Image>("iconPreview");
        if (string.IsNullOrEmpty(icoPath) || !File.Exists(icoPath)) { img.Source = null; return; }
        try {
            using (var fs = File.OpenRead(icoPath)) {
                var dec = new IconBitmapDecoder(fs, BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad);
                BitmapFrame best = dec.Frames[0];
                foreach (var f in dec.Frames) if (f.PixelWidth > best.PixelWidth) best = f;
                best.Freeze();
                img.Source = best;
            }
        } catch (Exception) { img.Source = null; }
    }

    void SetStatus(string text) { Part<TextBlock>("statusText").Text = text ?? ""; }
    void Info(string msg) { MessageBox.Show(win, msg, "万理一空的魔术工坊", MessageBoxButton.OK, MessageBoxImage.Information); }

    static void KillProcessTree(int pid) {
        if (pid <= 0) return;
        try {
            var psi = new ProcessStartInfo("taskkill.exe", "/PID " + pid + " /T /F") {
                UseShellExecute = false, CreateNoWindow = true,
            };
            using (var killer = Process.Start(psi)) {
                if (killer != null) killer.WaitForExit(3000);
            }
        } catch (Exception) { }
    }

    void CancelActiveAction() {
        if (!busy) return;
        actionCanceled = true;
        int pid = activeBridgePid;
        Part<Button>("cancelActionBtn").IsEnabled = false;
        SetStatus("正在取消当前操作...");
        if (pid > 0) Task.Run(() => KillProcessTree(pid));
    }

    async void RunAction(string tip, Dictionary<string, object> payload, Action<Dictionary<string, object>> onDone) {
        if (busy) return;
        busy = true;
        actionCanceled = false;
        SetStatus(tip);
        Part<ProgressBar>("busyBar").Visibility = Visibility.Visible;
        var cancelBtn = Part<Button>("cancelActionBtn");
        cancelBtn.IsEnabled = true;
        cancelBtn.Visibility = Visibility.Visible;
        try {
            string reply = await Task.Run(() => CallBridge(payload));
            if (actionCanceled) {
                SetStatus("已取消当前操作");
                return;
            }
            var parsed = json.Deserialize<Dictionary<string, object>>(reply);
            if (!Convert.ToBoolean(parsed["ok"])) {
                string err = Str(parsed, "error");
                SetStatus("操作失败：" + err);
                MessageBox.Show(win, err, "万理一空的魔术工坊", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            if (onDone != null) onDone(parsed["data"] as Dictionary<string, object>);
        } catch (Exception ex) {
            if (actionCanceled) {
                SetStatus("已取消当前操作");
            } else {
                SetStatus("执行异常：" + ex.Message);
                MessageBox.Show(win, ex.Message, "万理一空的魔术工坊", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        } finally {
            busy = false;
            actionCanceled = false;
            Part<ProgressBar>("busyBar").Visibility = Visibility.Collapsed;
            cancelBtn.Visibility = Visibility.Collapsed;
            cancelBtn.IsEnabled = true;
        }
    }

    string CallBridge(Dictionary<string, object> payload) {
        var psi = new ProcessStartInfo(pythonExe, "\"" + bridgeScript + "\"") {
            WorkingDirectory = projectRoot,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
        };
        psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        psi.EnvironmentVariables["PET_PRODUCT"] = currentProduct;
        if (!IsUserEdition) psi.EnvironmentVariables["PET_DEV_MODE"] = "1";

        using (var proc = Process.Start(psi)) {
            activeBridgePid = proc.Id;
            try {
                byte[] bytes = Encoding.UTF8.GetBytes(json.Serialize(payload));
                proc.StandardInput.BaseStream.Write(bytes, 0, bytes.Length);
                proc.StandardInput.Close();
                var errTask = proc.StandardError.ReadToEndAsync();
                string stdout = proc.StandardOutput.ReadToEnd().Trim();
                string stderr = errTask.Result.Trim();
                proc.WaitForExit();
                if (actionCanceled) return "";
                if (string.IsNullOrEmpty(stdout))
                    throw new InvalidOperationException(string.IsNullOrEmpty(stderr) ? "后台服务无响应" : stderr);
                return stdout;
            } finally {
                activeBridgePid = 0;
            }
        }
    }

    static string Str(Dictionary<string, object> dict, string key) {
        object v;
        return dict != null && dict.TryGetValue(key, out v) && v != null ? Convert.ToString(v) : "";
    }

    static ArrayList ListObj(Dictionary<string, object> dict, string key) {
        object v;
        return dict != null && dict.TryGetValue(key, out v) && v is ArrayList ? (ArrayList)v : new ArrayList();
    }

    int Run(Application app, string[] args) {
        win.Loaded += (s, e) => {
            RunAction("正在加载工作台...", new Dictionary<string, object> { { "action", "state" }, { "product", currentProduct } }, data => {
                ApplyState(data);
                SetStatus("已就绪");
                if (Array.IndexOf(args, "--smoke-test") >= 0) {
                    win.UpdateLayout();
                    win.Close();
                } else {
                    int shotIdx = Array.IndexOf(args, "--screenshot");
                    if (shotIdx >= 0 && shotIdx + 1 < args.Length) {
                        int pageIdx = Array.IndexOf(args, "--page");
                        int targetPage;
                        if (pageIdx >= 0 && pageIdx + 1 < args.Length && int.TryParse(args[pageIdx + 1], out targetPage)) {
                            Part<ListBox>("navList").SelectedIndex = targetPage;
                        }
                        win.UpdateLayout();
                        var bmp = new RenderTargetBitmap((int)win.ActualWidth * 2, (int)win.ActualHeight * 2, 192, 192, PixelFormats.Pbgra32);
                        bmp.Render(win);
                        var enc = new PngBitmapEncoder();
                        enc.Frames.Add(BitmapFrame.Create(bmp));
                        using (var fs = File.Create(args[shotIdx + 1])) enc.Save(fs);
                        win.Close();
                    }
                }
            });
        };
        return app.Run(win);
    }

    [STAThread]
    static int Main(string[] args) {
        var app = new Application();
        string initial = Environment.GetEnvironmentVariable("PET_PRODUCT") ?? "魔伊";
        return new StudioApp(initial).Run(app, args);
    }
}
