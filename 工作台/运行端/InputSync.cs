using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;

// Bongo Cat 风格专属立绘键鼠同步动作模组：
// 基于选定角色立绘自动定位下巴与脸部，让角色如参考图般探出小脑袋趴在 2.5D 透视书桌后，
// 配猫耳鼠标垫、正对角色的透视键区与完整五指二次元小手（待机扒桌沿，敲键/握鼠实时动作），开启自动置顶。
internal partial class Pet {
    [StructLayout(LayoutKind.Sequential)]
    struct NativePoint {
        public int X;
        public int Y;
    }

    [DllImport("user32.dll")]
    static extern bool GetCursorPos(out NativePoint pt);

    [DllImport("user32.dll")]
    static extern short GetAsyncKeyState(int vKey);

    sealed class DeskModuleConfig {
        public double chinY { get; set; }
        public double faceCenterX { get; set; }
        public double faceWidth { get; set; }
        public double eyeY { get; set; }
    }

    bool inputSync;
    bool hasTopmostBackup;
    bool topmostBeforeSync;
    double syncLeftArm;
    double syncRightArm;
    double syncHeadBounce;
    double syncHeadTilt;
    readonly bool[] prevKeyDown = new bool[256];

    Dictionary<string, DeskModuleConfig> deskModules = new Dictionary<string, DeskModuleConfig>();

    // Bongo Cat 透视书桌与外设
    Canvas inputPad;
    string padActorId = "";
    readonly Dictionary<string, Border> deskKeyCaps = new Dictionary<string, Border>();
    readonly Dictionary<string, TextBlock> deskKeyLabels = new Dictionary<string, TextBlock>();
    readonly Dictionary<string, Point> deskKeyCenters = new Dictionary<string, Point>();
    Border mouseLeftBtn, mouseRightBtn, mouseBody;
    TranslateTransform mouseSlide;
    double mouseOffsetX, mouseOffsetY;
    NativePoint lastCursorPos;
    bool hasLastCursor;

    // 完整五指仿真双手（鼠标五指手 + 键盘待机扒桌沿手 / 敲键五指拍击手）
    Canvas mouseHandVisual;
    TranslateTransform mouseHandPos;
    Canvas kbPeekHandVisual;   // 待机时扒在桌沿上的四指萌手
    Canvas kbTapHandVisual;    // 敲键盘时伸出的完整五指拍击手
    TranslateTransform kbTapPos;
    RotateTransform kbTapRot;
    Point kbRestPoint = new Point(162, 26);
    Point kbTargetPoint = new Point(162, 26);
    Point kbCurPoint = new Point(162, 26);
    double kbPressDepth;
    double mousePressDepth;
    double syncAnimPhase;

    // 全键盘常用按键 -> 10 个精致大透视键帽映射（确保任何按键都有精准对应高亮与小手拍击）
    static readonly Dictionary<int, string> VkToDeskKey = new Dictionary<int, string> {
        { 0x20, "Space" },
        { 0xA0, "Shift" }, { 0xA1, "Shift" }, { 0xA2, "Shift" }, { 0x10, "Shift" }, { 0x11, "Shift" }, { 0x12, "Shift" },
        { 0x51, "Q" }, { 0x31, "Q" }, { 0x09, "Q" }, { 0x1B, "Q" },
        { 0x57, "W" }, { 0x32, "W" }, { 0x26, "W" },
        { 0x45, "E" }, { 0x33, "E" }, { 0x49, "E" }, { 0x4F, "E" }, { 0x50, "E" }, { 0x38, "E" }, { 0x39, "E" }, { 0x30, "E" },
        { 0x52, "R" }, { 0x34, "R" }, { 0x35, "R" }, { 0x54, "R" }, { 0x59, "R" }, { 0x55, "R" }, { 0x36, "R" }, { 0x37, "R" }, { 0x08, "R" },
        { 0x41, "A" }, { 0x5A, "A" }, { 0x25, "A" }, { 0x14, "A" },
        { 0x53, "S" }, { 0x58, "S" }, { 0x28, "S" },
        { 0x44, "D" }, { 0x43, "D" }, { 0x4B, "D" }, { 0x4C, "D" }, { 0x27, "D" }, { 0xBA, "D" },
        { 0x46, "F" }, { 0x47, "F" }, { 0x48, "F" }, { 0x4A, "F" }, { 0x56, "F" }, { 0x42, "F" }, { 0x4E, "F" }, { 0x4D, "F" }, { 0x0D, "F" }, { 0xBC, "F" }, { 0xBE, "F" },
    };

    void LoadDeskModules() {
        deskModules.Clear();
        string path = System.IO.Path.Combine(home, "场景", "desk_modules.json");
        if (!File.Exists(path)) return;
        try {
            var parsed = new JavaScriptSerializer().Deserialize<Dictionary<string, DeskModuleConfig>>(File.ReadAllText(path));
            if (parsed != null) deskModules = parsed;
        } catch (Exception) { }
    }

    DeskModuleConfig GetDeskConfig(Actor host) {
        DeskModuleConfig cfg;
        if (host != null && host.Person != null && deskModules.TryGetValue(host.Person.id, out cfg) && cfg != null && cfg.chinY > 0.15)
            return cfg;
        return new DeskModuleConfig { chinY = 0.31, faceCenterX = 0.5, faceWidth = 0.22, eyeY = 0.21 };
    }

    void InitInputSyncPad() {
        LoadDeskModules();
        if (inputPad != null) return;
        inputPad = new Canvas {
            Width = 224,
            Height = 98,
            IsHitTestVisible = false,
            ClipToBounds = false,
            Visibility = inputSync ? Visibility.Visible : Visibility.Collapsed,
        };
        Panel.SetZIndex(inputPad, 5);
        stage.Children.Add(inputPad);
        RebuildInputSyncPadVisuals();
    }

    static Color MixColor(Color a, Color b, double ratio) {
        return Color.FromRgb(
            (byte)Math.Round(a.R * (1 - ratio) + b.R * ratio),
            (byte)Math.Round(a.G * (1 - ratio) + b.G * ratio),
            (byte)Math.Round(a.B * (1 - ratio) + b.B * ratio));
    }

    void RebuildInputSyncPadVisuals() {
        if (inputPad == null) return;
        inputPad.Children.Clear();
        deskKeyCaps.Clear();
        deskKeyLabels.Clear();
        deskKeyCenters.Clear();

        Actor host = actors.Count > 0 ? actors[0] : null;
        padActorId = host != null && host.Person != null ? host.Person.id : "";

        Color accent = ParseColor(theme != null ? theme.accent : "#C83A77", Color.FromRgb(200, 58, 119));
        Color bg = ParseColor(theme != null ? theme.bubbleBg : "#FFF8FB", Color.FromRgb(255, 248, 251));
        Color bd = ParseColor(theme != null ? theme.bubbleBorder : "#DEABC2", Color.FromRgb(222, 171, 194));
        Color txt = ParseColor(theme != null ? theme.text : "#5E354E", Color.FromRgb(94, 53, 78));

        Color deskTopLight = MixColor(accent, Colors.White, 0.52);
        Color deskTopDark = MixColor(accent, Color.FromRgb(85, 38, 65), 0.28);
        Color deskSideCol = MixColor(accent, Color.FromRgb(55, 25, 45), 0.42);
        Color lineCol = Color.FromRgb(72, 42, 56);
        Brush lineBrush = new SolidColorBrush(lineCol);
        Brush skinBrush = new SolidColorBrush(Color.FromRgb(255, 236, 226));
        Brush frillBrush = new SolidColorBrush(Color.FromRgb(255, 250, 252));

        // 1. 2.5D 斜透视 Bongo Cat 书桌（左上->右上微倾桌沿，左下->右下立体厚度边）
        // 顶面四角：TL(32, 8), TR(216, 26), BR(194, 78), BL(6, 56)
        var topGrad = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(1, 1) };
        topGrad.GradientStops.Add(new GradientStop(deskTopDark, 0));
        topGrad.GradientStops.Add(new GradientStop(deskTopLight, 0.72));
        topGrad.GradientStops.Add(new GradientStop(MixColor(deskTopLight, Colors.White, 0.25), 1));

        var deskFront = new Polygon {
            Points = new PointCollection { new Point(6, 56), new Point(194, 78), new Point(192, 92), new Point(4, 69) },
            Fill = new SolidColorBrush(deskSideCol),
            Stroke = lineBrush, StrokeThickness = 1.5, StrokeLineJoin = PenLineJoin.Round,
        };
        var deskRightSide = new Polygon {
            Points = new PointCollection { new Point(194, 78), new Point(216, 26), new Point(214, 39), new Point(192, 92) },
            Fill = new SolidColorBrush(MixColor(deskSideCol, Colors.Black, 0.22)),
            Stroke = lineBrush, StrokeThickness = 1.5, StrokeLineJoin = PenLineJoin.Round,
        };
        var deskSurface = new Polygon {
            Points = new PointCollection { new Point(32, 8), new Point(216, 26), new Point(194, 78), new Point(6, 56) },
            Fill = topGrad,
            Stroke = lineBrush, StrokeThickness = 1.6, StrokeLineJoin = PenLineJoin.Round,
            Effect = new DropShadowEffect { BlurRadius = 10, ShadowDepth = 3, Opacity = 0.24, Color = Color.FromRgb(45, 25, 45) },
        };
        inputPad.Children.Add(deskFront);
        inputPad.Children.Add(deskRightSide);
        inputPad.Children.Add(deskSurface);

        // 2. 猫耳造型鼠标垫（圆润猫脸 + 两只对称小猫耳 + 可爱白色猫胡须，呼应参考图）
        Color padCol = MixColor(bg, accent, 0.16);
        var catPad = new System.Windows.Shapes.Path {
            Data = Geometry.Parse("M 64,34 C 66,22 104,22 107,36 C 110,48 103,55 96,55 L 101,62 L 90,57 C 85,58 78,57 74,56 L 63,60 L 68,52 C 62,48 61,40 64,34 Z"),
            Fill = new SolidColorBrush(padCol),
            Stroke = new SolidColorBrush(Color.FromArgb(170, 255, 255, 255)),
            StrokeThickness = 1.2,
            StrokeLineJoin = PenLineJoin.Round,
        };
        inputPad.Children.Add(catPad);
        Brush whiskerBrush = new SolidColorBrush(Color.FromArgb(190, 255, 255, 255));
        foreach (string wPath in new[] { "M 64,39 L 70,40", "M 64,44 L 70,44", "M 100,42 L 106,41", "M 99,47 L 105,46" }) {
            inputPad.Children.Add(new System.Windows.Shapes.Path {
                Data = Geometry.Parse(wPath), Stroke = whiskerBrush, StrokeThickness = 1.1, StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round,
            });
        }

        // 3. 透视平面小鼠标（放在猫耳鼠标垫中央，正对角色方向：掌托朝上、左右键朝下）
        mouseSlide = new TranslateTransform(0, 0);
        var mouseGrid = new Grid { Width = 24, Height = 30 };
        mouseGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(16) });
        mouseGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(14) });
        mouseGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        mouseGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        Brush mouseBase = new SolidColorBrush(Color.FromRgb(235, 245, 255));
        var mPalm = new Border { CornerRadius = new CornerRadius(10, 10, 0, 0), Background = mouseBase };
        Grid.SetRow(mPalm, 0); Grid.SetColumnSpan(mPalm, 2);
        mouseRightBtn = new Border {
            CornerRadius = new CornerRadius(0, 0, 0, 9), Background = mouseBase,
            BorderBrush = new SolidColorBrush(bd), BorderThickness = new Thickness(0, 0.8, 0.6, 0),
        };
        Grid.SetRow(mouseRightBtn, 1); Grid.SetColumn(mouseRightBtn, 0);
        mouseLeftBtn = new Border {
            CornerRadius = new CornerRadius(0, 0, 9, 0), Background = mouseBase,
            BorderBrush = new SolidColorBrush(bd), BorderThickness = new Thickness(0.6, 0.8, 0, 0),
        };
        Grid.SetRow(mouseLeftBtn, 1); Grid.SetColumn(mouseLeftBtn, 1);
        var wheel = new Border { Width = 2.6, Height = 5.5, CornerRadius = new CornerRadius(1.3), Background = new SolidColorBrush(accent), HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center };
        Grid.SetRow(wheel, 1); Grid.SetColumnSpan(wheel, 2);
        mouseGrid.Children.Add(mPalm);
        mouseGrid.Children.Add(mouseRightBtn);
        mouseGrid.Children.Add(mouseLeftBtn);
        mouseGrid.Children.Add(wheel);

        var mTransform = new TransformGroup();
        mTransform.Children.Add(new RotateTransform(14, 12, 15));
        mTransform.Children.Add(mouseSlide);
        mouseBody = new Border {
            Width = 26, Height = 32, CornerRadius = new CornerRadius(11),
            Background = mouseBase, BorderBrush = lineBrush, BorderThickness = new Thickness(1.2),
            Child = mouseGrid, RenderTransform = mTransform,
        };
        Canvas.SetLeft(mouseBody, 73); Canvas.SetTop(mouseBody, 27);
        inputPad.Children.Add(mouseBody);

        // 4. 正对角色方向的斜透视大键帽区（参考图同款清晰 3 排：Shift/Space、F D S A、R E W Q）
        Brush keyBg = new SolidColorBrush(MixColor(bg, Colors.White, 0.62));
        Brush keyTxt = new SolidColorBrush(txt);
        Action<string, double, double, double, double> addKey = (id, x, y, w, h) => {
            var tb = new TextBlock {
                Text = id, FontSize = id.Length > 1 ? 6.6 : 8.2, FontWeight = FontWeights.SemiBold,
                Foreground = keyTxt, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center,
                TextAlignment = TextAlignment.Center,
            };
            var tg = new TransformGroup();
            tg.Children.Add(new SkewTransform(-20, 5.5));
            var tr = new TranslateTransform(0, 0);
            tg.Children.Add(tr);
            var cap = new Border {
                Width = w, Height = h, CornerRadius = new CornerRadius(3.5),
                Background = keyBg, BorderBrush = lineBrush, BorderThickness = new Thickness(1.0),
                Child = tb, RenderTransform = tg, Tag = tr,
            };
            Canvas.SetLeft(cap, x); Canvas.SetTop(cap, y);
            inputPad.Children.Add(cap);
            deskKeyCaps[id] = cap;
            deskKeyLabels[id] = tb;
            deskKeyCenters[id] = new Point(x + w * 0.45, y + h * 0.55);
        };

        // 顶排（近角色）：Shift / Space
        addKey("Shift", 125, 25, 32, 11.5);
        addKey("Space", 161, 29, 36, 11.5);
        // 中排（正对角色镜像：F D S A）
        addKey("F", 121, 39, 17, 11);
        addKey("D", 141, 41, 17, 11);
        addKey("S", 161, 43, 17, 11);
        addKey("A", 181, 45, 17, 11);
        // 底排（远角色镜像：R E W Q）
        addKey("R", 113, 53, 17, 11);
        addKey("E", 133, 55, 17, 11);
        addKey("W", 153, 57, 17, 11);
        addKey("Q", 173, 59, 17, 11);

        kbRestPoint = new Point(162, 26);
        kbTargetPoint = kbCurPoint = kbRestPoint;

        // 5. 完整五指二次元仿真小手
        // (a) 画面左侧：角色右手（带蕾丝荷叶边袖口 + 完整 5 根弯曲手指紧握鼠标）
        mouseHandPos = new TranslateTransform(86, 34);
        mouseHandVisual = BuildFiveFingerMouseHand(skinBrush, frillBrush, lineBrush, new SolidColorBrush(accent));
        mouseHandVisual.RenderTransform = mouseHandPos;
        inputPad.Children.Add(mouseHandVisual);

        // (b) 画面右侧：待机时扒在桌沿上的 4 指萌手（参考图同款！）
        kbPeekHandVisual = BuildDeskEdgePeekHand(skinBrush, lineBrush);
        Canvas.SetLeft(kbPeekHandVisual, 152);
        Canvas.SetTop(kbPeekHandVisual, 15);
        inputPad.Children.Add(kbPeekHandVisual);

        // (c) 画面右侧：敲击键盘时探出的完整五指拍击手（平时隐藏，按键时精准飞到对应键帽上！）
        kbTapPos = new TranslateTransform(kbCurPoint.X, kbCurPoint.Y);
        kbTapRot = new RotateTransform(0);
        var tapGroup = new TransformGroup();
        tapGroup.Children.Add(kbTapRot);
        tapGroup.Children.Add(kbTapPos);
        kbTapHandVisual = BuildFiveFingerKeyHand(skinBrush, frillBrush, lineBrush, new SolidColorBrush(accent));
        kbTapHandVisual.RenderTransform = tapGroup;
        kbTapHandVisual.Visibility = Visibility.Collapsed;
        inputPad.Children.Add(kbTapHandVisual);

        UpdateSimulatedHands(0);
        LayoutInputSyncPad();
    }

    // 完整五指二次元握鼠标小手（带荷叶边袖口 + 大拇指、食指、中指、无名指、小指 5 指清晰）
    static Canvas BuildFiveFingerMouseHand(Brush skin, Brush frill, Brush outline, Brush ribbon) {
        var c = new Canvas {
            Width = 44, Height = 44,
            Effect = new DropShadowEffect { BlurRadius = 4, ShadowDepth = 1.5, Opacity = 0.2, Color = Color.FromRgb(50, 28, 45) },
        };
        // 荷叶边蕾丝袖口（斜向右上方连接桌沿后方）
        var cuff = new System.Windows.Shapes.Path {
            Data = Geometry.Parse("M 10,-16 Q 16,-20 22,-13 Q 27,-9 22,-3 Q 18,1 12,-2 Q 6,-6 10,-16 Z"),
            Fill = frill, Stroke = outline, StrokeThickness = 1.2,
        };
        var bow = new Border { Width = 14, Height = 3.5, CornerRadius = new CornerRadius(1.8), Background = ribbon, RenderTransform = new RotateTransform(32) };
        Canvas.SetLeft(bow, 8); Canvas.SetTop(bow, -11);
        // 手背与手腕
        var palm = new System.Windows.Shapes.Path {
            Data = Geometry.Parse("M 10,-8 Q 18,-4 15,5 Q 11,11 1,10 Q -8,8 -8,1 Q -6,-7 10,-8 Z"),
            Fill = skin, Stroke = outline, StrokeThickness = 1.25,
        };
        // 5 根自然弯曲手指（从右到左：大拇指、食指、中指、无名指、小指，食指/中指搭在鼠标左右键）
        string[] fingers = {
            "M 12,1 Q 17,4 16,10 Q 13,13 10,9 Q 9,5 12,1 Z",          // 大拇指
            "M 6,5 Q 10,10 8,17 Q 4,19 2,14 Q 2,9 6,5 Z",             // 食指（左键）
            "M 0,6 Q 4,12 2,18 Q -2,20 -4,15 Q -4,9 0,6 Z",           // 中指（右键）
            "M -5,5 Q -2,11 -4,16 Q -7,17 -9,13 Q -9,8 -5,5 Z",       // 无名指
            "M -8,2 Q -6,7 -8,12 Q -11,13 -12,9 Q -12,5 -8,2 Z",      // 小指
        };
        c.Children.Add(cuff);
        c.Children.Add(bow);
        c.Children.Add(palm);
        foreach (string f in fingers) {
            c.Children.Add(new System.Windows.Shapes.Path { Data = Geometry.Parse(f), Fill = skin, Stroke = outline, StrokeThickness = 1.1 });
        }
        return c;
    }

    // 待机时轻轻扒在桌沿上的可爱四指小手（顺着 2.5D 斜桌沿微微右倾）
    static Canvas BuildDeskEdgePeekHand(Brush skin, Brush outline) {
        var c = new Canvas { Width = 32, Height = 16, RenderTransform = new RotateTransform(5.8) };
        double[] xs = { 0, 5.2, 10.4, 15.6 };
        double[] ys = { 1.4, 0.4, 0.8, 2.2 };
        for (int i = 0; i < 4; i++) {
            var finger = new Ellipse {
                Width = 6.0, Height = 9.0, Fill = skin, Stroke = outline, StrokeThickness = 1.15,
                RenderTransform = new RotateTransform(-8 + i * 4.5),
            };
            Canvas.SetLeft(finger, xs[i]); Canvas.SetTop(finger, ys[i]);
            c.Children.Add(finger);
        }
        return c;
    }

    // 敲键盘时伸出的完整五指拍击小手（清晰五指 + 荷叶边袖口）
    static Canvas BuildFiveFingerKeyHand(Brush skin, Brush frill, Brush outline, Brush ribbon) {
        var c = new Canvas {
            Width = 42, Height = 42,
            Effect = new DropShadowEffect { BlurRadius = 4, ShadowDepth = 1.5, Opacity = 0.2, Color = Color.FromRgb(50, 28, 45) },
        };
        var cuff = new System.Windows.Shapes.Path {
            Data = Geometry.Parse("M -16,-14 Q -10,-19 -4,-13 Q 1,-8 -4,-2 Q -10,1 -16,-4 Q -20,-9 -16,-14 Z"),
            Fill = frill, Stroke = outline, StrokeThickness = 1.2,
        };
        var bow = new Border { Width = 13, Height = 3.5, CornerRadius = new CornerRadius(1.8), Background = ribbon, RenderTransform = new RotateTransform(-26) };
        Canvas.SetLeft(bow, -14); Canvas.SetTop(bow, -8);
        var palm = new System.Windows.Shapes.Path {
            Data = Geometry.Parse("M -8,-8 Q 4,-9 9,-1 Q 10,7 1,10 Q -9,9 -10,1 Q -11,-5 -8,-8 Z"),
            Fill = skin, Stroke = outline, StrokeThickness = 1.25,
        };
        string[] fingers = {
            "M -10,0 Q -14,5 -12,10 Q -9,12 -6,8 Q -6,4 -10,0 Z",     // 大拇指
            "M -5,5 Q -7,12 -4,17 Q -1,18 1,13 Q 1,8 -5,5 Z",         // 食指
            "M 0,6 Q -1,13 2,18 Q 5,19 7,13 Q 6,8 0,6 Z",             // 中指
            "M 5,5 Q 5,11 8,15 Q 11,16 12,11 Q 10,7 5,5 Z",           // 无名指
            "M 8,2 Q 9,7 11,11 Q 14,11 14,7 Q 12,4 8,2 Z",            // 小指
        };
        c.Children.Add(cuff);
        c.Children.Add(bow);
        c.Children.Add(palm);
        foreach (string f in fingers) {
            c.Children.Add(new System.Windows.Shapes.Path { Data = Geometry.Parse(f), Fill = skin, Stroke = outline, StrokeThickness = 1.1 });
        }
        return c;
    }

    void UpdateSimulatedHands(double breathOffset) {
        if (mouseHandVisual == null || kbPeekHandVisual == null || kbTapHandVisual == null) return;
        // 1. 鼠标五指手：紧贴小鼠标同步滑行与点击下压
        mouseHandPos.X = 86 + mouseOffsetX;
        mouseHandPos.Y = 31 + mouseOffsetY + mousePressDepth * 2.6 + breathOffset * 0.35;

        // 2. 键盘手：敲键时显示完整五指拍击手在目标键帽上拍击；待机时显示四指萌手轻扒桌沿！
        bool tapping = kbPressDepth > 0.08;
        kbTapHandVisual.Visibility = tapping ? Visibility.Visible : Visibility.Collapsed;
        kbPeekHandVisual.Visibility = tapping ? Visibility.Collapsed : Visibility.Visible;
        if (tapping) {
            kbTapPos.X = kbCurPoint.X;
            kbTapPos.Y = kbCurPoint.Y - 9.0 + kbPressDepth * 4.5;
            kbTapRot.Angle = Math.Max(-14, Math.Min(14, (kbCurPoint.X - 152) * 0.16));
        } else {
            Canvas.SetTop(kbPeekHandVisual, 15 + breathOffset * 0.45);
        }
    }

    // 读取该角色的 desk_modules.json 下巴精准坐标，将 2.5D 透视书桌紧贴下巴下方并沿斜桌沿精准裁切身体
    void LayoutInputSyncPad() {
        if (inputPad == null) return;
        bool active = inputSync && !preview && audition == null && actors.Count > 0;
        inputPad.Visibility = active ? Visibility.Visible : Visibility.Collapsed;
        foreach (var a in actors) {
            if (!active) a.Portrait.Clip = null;
        }
        if (!active) return;

        var host = actors[0];
        if (host.Person != null && host.Person.id != padActorId) RebuildInputSyncPadVisuals();

        var cfg = GetDeskConfig(host);
        double scale = Math.Max(0.72, Math.Min(1.75, host.Portrait.Width / 192.0));
        inputPad.RenderTransformOrigin = new Point(0.5, 0.0);
        inputPad.RenderTransform = new ScaleTransform(scale, scale);

        // 桌沿精准贴在角色下巴/小嘴正下方（chinY），只露可爱脑袋探出桌沿，彻底告别任何肩膀/手臂割裂！
        double portraitTop = host.Anchor.Y - host.Portrait.Height * 0.5;
        double chinScreenY = portraitTop + host.Portrait.Height * cfg.chinY;
        double deskY = chinScreenY - 19 * scale;
        double faceScreenX = (host.Anchor.X - host.Portrait.Width * 0.5) + host.Portrait.Width * cfg.faceCenterX;
        double left = faceScreenX - inputPad.Width * 0.62;
        left = Math.Max(2, Math.Min(Width - inputPad.Width - 2, left));
        deskY = Math.Max(4, Math.Min(Height - inputPad.Height * scale - 2, deskY));
        Canvas.SetLeft(inputPad, left);
        Canvas.SetTop(inputPad, deskY);

        // 沿 2.5D 桌沿后缘做斜边裁切，保证角色脑袋干净趴在桌沿后面，桌底绝不露身子或腿！
        double relYLeft = Math.Max(4, (deskY + 12 * scale) - portraitTop);
        double relYRight = Math.Max(4, (deskY + 27 * scale) - portraitTop);
        double w = host.Portrait.Width;
        var clipFig = new PathFigure { StartPoint = new Point(0, 0), IsClosed = true };
        clipFig.Segments.Add(new LineSegment(new Point(w, 0), true));
        clipFig.Segments.Add(new LineSegment(new Point(w, relYRight), true));
        clipFig.Segments.Add(new LineSegment(new Point(0, relYLeft), true));
        host.Portrait.Clip = new PathGeometry(new[] { clipFig });
    }

    // 开启键鼠同步模式：自动置顶，关闭散步、特殊动作与语音，专心进入 Bongo Cat 趴桌状态
    void SetInputSync(bool enabled) {
        inputSync = enabled;
        if (enabled) {
            if (!hasTopmostBackup) {
                topmostBeforeSync = Topmost;
                hasTopmostBackup = true;
            }
            Topmost = true;
            roaming = false;
            opening = false;
            StopVoice();
            StopMagic();
            if (pairActivity != null) EndPairActivity();
            replies.Clear();
            foreach (var a in actors) {
                a.Chosen = null;
                a.Motion = null;
                a.Face = 0;
                a.Body.SpeechUntil = DateTime.MinValue;
                a.Body.ReactUntil = DateTime.MinValue;
            }
            bubble.Visibility = Visibility.Collapsed;
            bubbleUntil = DateTime.MinValue;
        } else {
            if (hasTopmostBackup) {
                Topmost = topmostBeforeSync;
                hasTopmostBackup = false;
            }
            syncLeftArm = syncRightArm = syncHeadBounce = syncHeadTilt = 0;
            kbPressDepth = mousePressDepth = 0;
            Array.Clear(prevKeyDown, 0, prevKeyDown.Length);
        }
        LayoutInputSyncPad();
        SyncPreferences();
    }

    void PollInputSync(double dt) {
        if (!inputSync || preview || audition != null) {
            syncLeftArm = syncRightArm = syncHeadBounce = syncHeadTilt = 0;
            return;
        }
        if (inputPad == null) InitInputSyncPad();
        LayoutInputSyncPad();

        double safeDt = Math.Max(0.004, Math.Min(0.1, dt));
        syncAnimPhase += safeDt;
        double decay = Math.Exp(-safeDt / 0.12);
        syncHeadBounce *= decay;
        syncHeadTilt *= decay;

        Color accent = ParseColor(theme != null ? theme.accent : "#C83A77", Color.FromRgb(200, 58, 119));
        Color bg = ParseColor(theme != null ? theme.bubbleBg : "#FFF8FB", Color.FromRgb(255, 248, 251));
        Color txt = ParseColor(theme != null ? theme.text : "#5E354E", Color.FromRgb(94, 53, 78));
        Brush activeBg = new SolidColorBrush(accent);
        Brush normalBg = new SolidColorBrush(MixColor(bg, Colors.White, 0.55));
        Brush activeFg = Brushes.White;
        Brush normalFg = new SolidColorBrush(txt);

        var activeDeskKeys = new HashSet<string>();
        bool anyKeyDown = false;
        bool anyKeyEdge = false;
        Point latestKeyCenter = kbTargetPoint;

        foreach (var kv in VkToDeskKey) {
            int vk = kv.Key;
            bool down = (GetAsyncKeyState(vk) & 0x8000) != 0;
            bool edge = down && !prevKeyDown[vk];
            prevKeyDown[vk] = down;
            if (down) {
                activeDeskKeys.Add(kv.Value);
                anyKeyDown = true;
                Point pt;
                if (deskKeyCenters.TryGetValue(kv.Value, out pt) && (edge || !anyKeyEdge))
                    latestKeyCenter = pt;
            }
            if (edge) {
                anyKeyEdge = true;
                Point pt;
                if (deskKeyCenters.TryGetValue(kv.Value, out pt)) latestKeyCenter = pt;
            }
        }

        foreach (var kv in deskKeyCaps) {
            bool on = activeDeskKeys.Contains(kv.Key);
            kv.Value.Background = on ? activeBg : normalBg;
            deskKeyLabels[kv.Key].Foreground = on ? activeFg : normalFg;
            var tr = kv.Value.Tag as TranslateTransform;
            if (tr != null) tr.Y = on ? 1.6 : 0;
        }

        if (anyKeyDown) {
            kbTargetPoint = latestKeyCenter;
            kbPressDepth = Math.Min(1.0, kbPressDepth + safeDt * 22.0);
        } else {
            kbPressDepth = Math.Max(0.0, kbPressDepth - safeDt * 11.0);
        }

        double handFollow = 1.0 - Math.Exp(-safeDt / 0.028);
        kbCurPoint = new Point(
            kbCurPoint.X + (kbTargetPoint.X - kbCurPoint.X) * handFollow,
            kbCurPoint.Y + (kbTargetPoint.Y - kbCurPoint.Y) * handFollow);

        // 鼠标左右键高亮与按压
        bool mLeft = (GetAsyncKeyState(0x01) & 0x8000) != 0;
        bool mRight = (GetAsyncKeyState(0x02) & 0x8000) != 0;
        bool mLeftEdge = mLeft && !prevKeyDown[0x01];
        bool mRightEdge = mRight && !prevKeyDown[0x02];
        prevKeyDown[0x01] = mLeft;
        prevKeyDown[0x02] = mRight;
        Brush mouseIdle = new SolidColorBrush(Color.FromRgb(235, 245, 255));
        if (mouseLeftBtn != null) mouseLeftBtn.Background = mLeft ? activeBg : mouseIdle;
        if (mouseRightBtn != null) mouseRightBtn.Background = mRight ? activeBg : mouseIdle;
        if (mLeft || mRight) mousePressDepth = Math.Min(1.0, mousePressDepth + safeDt * 22.0);
        else mousePressDepth = Math.Max(0.0, mousePressDepth - safeDt * 12.0);

        NativePoint cur;
        if (GetCursorPos(out cur)) {
            if (hasLastCursor) {
                double dx = cur.X - lastCursorPos.X;
                double dy = cur.Y - lastCursorPos.Y;
                mouseOffsetX = Math.Max(-8.0, Math.Min(8.0, mouseOffsetX * 0.90 - dx * 0.07));
                mouseOffsetY = Math.Max(-6.5, Math.Min(6.5, mouseOffsetY * 0.90 + dy * 0.06));
                if (mouseSlide != null) {
                    mouseSlide.X = mouseOffsetX;
                    mouseSlide.Y = mouseOffsetY;
                }
            }
            lastCursorPos = cur;
            hasLastCursor = true;
        }

        if (anyKeyEdge) {
            syncHeadBounce = 0.78;
            syncHeadTilt = (latestKeyCenter.X - 152) * 0.015;
        }
        if (!pressed && !ContextMenu.IsOpen && (mLeftEdge || mRightEdge)) {
            syncHeadBounce = Math.Max(syncHeadBounce, 0.58);
            syncHeadTilt = -0.35;
        }

        UpdateSimulatedHands(Math.Sin(syncAnimPhase * 2.6) * 1.1);
    }

    int CaptureDeskShot(Application app, string outputPath) {
        testingSettings = true;
        ShowActivated = false;
        Topmost = false;
        SetInputSync(true);
        var timer = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromMilliseconds(120) };
        int ticks = 0;
        timer.Tick += delegate {
            ticks++;
            var actor = actors.Count > 0 ? actors[0] : null;
            if (actor != null && actor.Model != null && actor.Model.Bitmap == null && ticks < 40) return;
            if (ticks < 8) return;
            timer.Stop();
            try {
                UpdateLayout();
                int w = Math.Max(1, (int)Math.Ceiling(ActualWidth * 2));
                int h = Math.Max(1, (int)Math.Ceiling(ActualHeight * 2));
                var rtb = new RenderTargetBitmap(w, h, 192, 192, PixelFormats.Pbgra32);
                rtb.Render(stage);
                var enc = new PngBitmapEncoder();
                enc.Frames.Add(BitmapFrame.Create(rtb));
                Directory.CreateDirectory(System.IO.Path.GetDirectoryName(outputPath));
                using (var fs = File.Create(outputPath)) enc.Save(fs);
            } catch (Exception ex) { Console.WriteLine(ex); }
            Close();
        };
        timer.Start();
        app.Run(this);
        return File.Exists(outputPath) ? 0 : 1;
    }

    bool TryGetGlobalLook(Actor actor, out double x, out double y) {
        x = y = 0;
        if (!inputSync || preview || pressed || ContextMenu.IsOpen) return false;
        NativePoint pt;
        if (!GetCursorPos(out pt)) return false;
        var source = PresentationSource.FromVisual(this);
        if (source == null || source.CompositionTarget == null) return false;
        Point cursorDip = source.CompositionTarget.TransformFromDevice.Transform(new Point(pt.X, pt.Y));
        double centerX = Left + actor.Anchor.X;
        double centerY = Top + actor.Anchor.Y - actor.Portrait.Height * 0.25;
        double dx = cursorDip.X - centerX;
        double dy = cursorDip.Y - centerY;
        x = Math.Tanh(dx / 420.0);
        y = Math.Tanh(-dy / 320.0);
        return true;
    }
}
