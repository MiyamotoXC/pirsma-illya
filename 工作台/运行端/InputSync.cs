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

// 专属立绘键鼠同步动作模组：
// 保留选定立绘的完整上半身（头、领口、胸口与双肩），桌沿位于腰际；
// 从角色真实双肩自然伸出与原立绘同肤色、同衣袖配色、细描边的柔美弯曲双臂与双手，
// 左侧握鼠、右侧敲击 180° 正对角色的透视键区（Space D S A / R E W Q / 7 6 5 4 3 2 1），开启自动置顶。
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
        public double waistY { get; set; }
        public double faceCenterX { get; set; }
        public double faceWidth { get; set; }
        public double eyeY { get; set; }
        public double shoulderLeftX { get; set; }
        public double shoulderRightX { get; set; }
        public double shoulderY { get; set; }
        public string skinColor { get; set; }
        public string skinShade { get; set; }
        public string sleeveColor { get; set; }
        public string sleeveShade { get; set; }
        public string cuffColor { get; set; }
        public string outlineColor { get; set; }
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

    // 透视书桌与外设层（ZIndex = 5）
    Canvas inputPad;
    // 连肩自然双臂浮层（ZIndex = 6，使用 stage 舞台坐标系，直接连接角色真实双肩与键鼠手位）
    Canvas armOverlay;
    string padActorId = "";
    double padLeft, padTop, padScale = 1.0;

    readonly Dictionary<string, Border> deskKeyCaps = new Dictionary<string, Border>();
    readonly Dictionary<string, TextBlock> deskKeyLabels = new Dictionary<string, TextBlock>();
    readonly Dictionary<string, Point> deskKeyCenters = new Dictionary<string, Point>();
    Border mouseLeftBtn, mouseRightBtn, mouseBody;
    TranslateTransform mouseSlide;
    double mouseOffsetX, mouseOffsetY;
    NativePoint lastCursorPos;
    bool hasLastCursor;

    // 实时 IK 双臂（衣袖路径 + 袖口饰带 + 纤细手腕 + 柔美二次元小手）
    System.Windows.Shapes.Path leftSleevePath, leftCuffPath, leftWristPath, leftHandPath;
    System.Windows.Shapes.Path rightSleevePath, rightCuffPath, rightWristPath, rightHandPath;
    Point kbRestLocal = new Point(158, 42);
    Point kbTargetLocal = new Point(158, 42);
    Point kbCurLocal = new Point(158, 42);
    double kbPressDepth;
    double mousePressDepth;
    double syncAnimPhase;

    // 全键盘常用按键 -> 15 个倒置透视键帽映射（Space D S A / R E W Q / 7 6 5 4 3 2 1）
    static readonly Dictionary<int, string> VkToDeskKey = new Dictionary<int, string> {
        { 0x20, "Space" }, { 0x0D, "Space" }, { 0x10, "Space" }, { 0xA0, "Space" }, { 0xA1, "Space" }, { 0x11, "Space" }, { 0xA2, "Space" }, { 0x12, "Space" },
        { 0x41, "A" }, { 0x5A, "A" }, { 0x14, "A" }, { 0x25, "A" },
        { 0x53, "S" }, { 0x58, "S" }, { 0x28, "S" },
        { 0x44, "D" }, { 0x43, "D" }, { 0x46, "D" }, { 0x47, "D" }, { 0x48, "D" }, { 0x4A, "D" }, { 0x4B, "D" }, { 0x4C, "D" }, { 0x56, "D" }, { 0x42, "D" }, { 0x4E, "D" }, { 0x4D, "D" }, { 0x27, "D" },
        { 0x51, "Q" }, { 0x09, "Q" }, { 0x1B, "Q" },
        { 0x57, "W" }, { 0x26, "W" },
        { 0x45, "E" }, { 0x49, "E" }, { 0x4F, "E" }, { 0x50, "E" },
        { 0x52, "R" }, { 0x54, "R" }, { 0x59, "R" }, { 0x55, "R" }, { 0x08, "R" },
        { 0x31, "1" }, { 0x61, "1" },
        { 0x32, "2" }, { 0x62, "2" },
        { 0x33, "3" }, { 0x63, "3" },
        { 0x34, "4" }, { 0x64, "4" },
        { 0x35, "5" }, { 0x65, "5" }, { 0x38, "5" },
        { 0x36, "6" }, { 0x66, "6" }, { 0x39, "6" },
        { 0x37, "7" }, { 0x67, "7" }, { 0x30, "7" },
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
        if (host != null && host.Person != null && deskModules.TryGetValue(host.Person.id, out cfg) && cfg != null && cfg.waistY > 0.25)
            return cfg;
        return new DeskModuleConfig {
            chinY = 0.31, waistY = 0.51, faceCenterX = 0.5, faceWidth = 0.24, eyeY = 0.21,
            shoulderLeftX = 0.38, shoulderRightX = 0.62, shoulderY = 0.37,
            skinColor = "#FFECDF", skinShade = "#EED5C5",
            sleeveColor = "#FFF4F8", sleeveShade = "#E5D5DF",
            cuffColor = "#C83A77", outlineColor = "#6A4556",
        };
    }

    void InitInputSyncPad() {
        LoadDeskModules();
        if (inputPad != null) return;
        inputPad = new Canvas {
            Width = 228,
            Height = 104,
            IsHitTestVisible = false,
            ClipToBounds = false,
            Visibility = inputSync ? Visibility.Visible : Visibility.Collapsed,
        };
        Panel.SetZIndex(inputPad, 5);
        stage.Children.Add(inputPad);

        armOverlay = new Canvas {
            IsHitTestVisible = false,
            ClipToBounds = false,
            Visibility = inputSync ? Visibility.Visible : Visibility.Collapsed,
        };
        Panel.SetZIndex(armOverlay, 6);
        stage.Children.Add(armOverlay);

        RebuildInputSyncPadVisuals();
    }

    static Color MixColor(Color a, Color b, double ratio) {
        return Color.FromRgb(
            (byte)Math.Round(a.R * (1 - ratio) + b.R * ratio),
            (byte)Math.Round(a.G * (1 - ratio) + b.G * ratio),
            (byte)Math.Round(a.B * (1 - ratio) + b.B * ratio));
    }

    void RebuildInputSyncPadVisuals() {
        if (inputPad == null || armOverlay == null) return;
        inputPad.Children.Clear();
        armOverlay.Children.Clear();
        deskKeyCaps.Clear();
        deskKeyLabels.Clear();
        deskKeyCenters.Clear();

        Actor host = actors.Count > 0 ? actors[0] : null;
        padActorId = host != null && host.Person != null ? host.Person.id : "";
        var cfg = GetDeskConfig(host);

        Color accent = ParseColor(theme != null ? theme.accent : "#C83A77", Color.FromRgb(200, 58, 119));
        Color bg = ParseColor(theme != null ? theme.bubbleBg : "#FFF8FB", Color.FromRgb(255, 248, 251));
        Color txt = ParseColor(theme != null ? theme.text : "#5E354E", Color.FromRgb(94, 53, 78));

        Color skinCol = ParseColor(cfg.skinColor, Color.FromRgb(255, 236, 223));
        Color skinShadeCol = ParseColor(cfg.skinShade, Color.FromRgb(238, 213, 197));
        Color sleeveCol = ParseColor(cfg.sleeveColor, Color.FromRgb(255, 244, 248));
        Color sleeveShadeCol = ParseColor(cfg.sleeveShade, Color.FromRgb(229, 213, 223));
        Color cuffCol = ParseColor(cfg.cuffColor, accent);
        Color outlineCol = ParseColor(cfg.outlineColor, Color.FromRgb(92, 62, 74));

        Brush deskLineBrush = new SolidColorBrush(MixColor(outlineCol, Color.FromRgb(55, 42, 52), 0.35));
        Brush armOutlineBrush = new SolidColorBrush(Color.FromArgb(205, outlineCol.R, outlineCol.G, outlineCol.B));

        // 1. 清爽微倾 2.5D 桌板（左上向右下微斜，贴合参考图的干净平面透视感）
        Color surfaceTop = MixColor(bg, Colors.White, 0.78);
        Color surfaceBot = MixColor(bg, accent, 0.08);
        Color sideCol = MixColor(accent, Color.FromRgb(95, 72, 88), 0.42);
        var topGrad = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(0, 1) };
        topGrad.GradientStops.Add(new GradientStop(surfaceTop, 0));
        topGrad.GradientStops.Add(new GradientStop(surfaceBot, 1));

        var deskFront = new Polygon {
            Points = new PointCollection { new Point(6, 70), new Point(200, 91), new Point(199, 98), new Point(5, 77) },
            Fill = new SolidColorBrush(sideCol),
            Stroke = deskLineBrush, StrokeThickness = 1.2, StrokeLineJoin = PenLineJoin.Round,
        };
        var deskRightSide = new Polygon {
            Points = new PointCollection { new Point(200, 91), new Point(222, 34), new Point(221, 41), new Point(199, 98) },
            Fill = new SolidColorBrush(MixColor(sideCol, Colors.Black, 0.22)),
            Stroke = deskLineBrush, StrokeThickness = 1.2, StrokeLineJoin = PenLineJoin.Round,
        };
        var deskSurface = new Polygon {
            Points = new PointCollection { new Point(28, 14), new Point(222, 34), new Point(200, 91), new Point(6, 70) },
            Fill = topGrad,
            Stroke = deskLineBrush, StrokeThickness = 1.4, StrokeLineJoin = PenLineJoin.Round,
            Effect = new DropShadowEffect { BlurRadius = 8, ShadowDepth = 2.5, Opacity = 0.18, Color = Color.FromRgb(45, 30, 45) },
        };
        inputPad.Children.Add(deskFront);
        inputPad.Children.Add(deskRightSide);
        inputPad.Children.Add(deskSurface);

        // 2. 左侧圆角透视鼠标垫（参考图同款干净平面鼠标垫）
        Color padFill = MixColor(accent, Color.FromRgb(176, 176, 184), 0.72);
        var mousePad = new Polygon {
            Points = new PointCollection { new Point(36, 23), new Point(100, 30), new Point(85, 72), new Point(21, 64) },
            Fill = new SolidColorBrush(padFill),
            Stroke = new SolidColorBrush(MixColor(padFill, Colors.Black, 0.25)),
            StrokeThickness = 1.0,
            StrokeLineJoin = PenLineJoin.Round,
        };
        inputPad.Children.Add(mousePad);

        // 3. 左侧平面小鼠标（掌托朝上、左右键朝下正对角色，放在鼠标垫中央）
        mouseSlide = new TranslateTransform(0, 0);
        var mouseGrid = new Grid { Width = 22, Height = 28 };
        mouseGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(15) });
        mouseGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(13) });
        mouseGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        mouseGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        Brush mouseBase = new SolidColorBrush(Colors.White);
        Brush mouseBorder = new SolidColorBrush(MixColor(accent, Color.FromRgb(185, 175, 185), 0.55));
        var mPalm = new Border { CornerRadius = new CornerRadius(9, 9, 0, 0), Background = mouseBase };
        Grid.SetRow(mPalm, 0); Grid.SetColumnSpan(mPalm, 2);
        mouseRightBtn = new Border {
            CornerRadius = new CornerRadius(0, 0, 0, 8), Background = mouseBase,
            BorderBrush = mouseBorder, BorderThickness = new Thickness(0, 0.8, 0.6, 0),
        };
        Grid.SetRow(mouseRightBtn, 1); Grid.SetColumn(mouseRightBtn, 0);
        mouseLeftBtn = new Border {
            CornerRadius = new CornerRadius(0, 0, 8, 0), Background = mouseBase,
            BorderBrush = mouseBorder, BorderThickness = new Thickness(0.6, 0.8, 0, 0),
        };
        Grid.SetRow(mouseLeftBtn, 1); Grid.SetColumn(mouseLeftBtn, 1);
        var wheel = new Border {
            Width = 2.4, Height = 5.0, CornerRadius = new CornerRadius(1.2),
            Background = new SolidColorBrush(accent), HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center,
        };
        Grid.SetRow(wheel, 1); Grid.SetColumnSpan(wheel, 2);
        mouseGrid.Children.Add(mPalm);
        mouseGrid.Children.Add(mouseRightBtn);
        mouseGrid.Children.Add(mouseLeftBtn);
        mouseGrid.Children.Add(wheel);

        var mTransform = new TransformGroup();
        mTransform.Children.Add(new RotateTransform(14, 11, 14));
        mTransform.Children.Add(mouseSlide);
        mouseBody = new Border {
            Width = 24, Height = 30, CornerRadius = new CornerRadius(10),
            Background = mouseBase, BorderBrush = deskLineBrush, BorderThickness = new Thickness(1.1),
            Child = mouseGrid, RenderTransform = mTransform,
        };
        Canvas.SetLeft(mouseBody, 49); Canvas.SetTop(mouseBody, 31);
        inputPad.Children.Add(mouseBody);

        // 4. 右侧参考图同款倒置键盘（所有字母 180° 倒置正对角色！）：
        // 顶排（靠近角色）：Space(宽条) D S A
        // 中排：R E W Q
        // 底排（靠近观众）：7 6 5 4 3 2 1
        Brush keyBg = new SolidColorBrush(Colors.White);
        Brush keyTxt = new SolidColorBrush(MixColor(txt, Color.FromRgb(45, 38, 46), 0.45));
        Action<string, string, double, double, double, double, double> addKey = (id, label, x, y, w, h, fz) => {
            var tb = new TextBlock {
                Text = label,
                FontSize = fz,
                FontWeight = FontWeights.Bold,
                Foreground = keyTxt,
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center,
                RenderTransformOrigin = new Point(0.5, 0.5),
                // 字母 180° 旋转倒置，完全正对角色方向（与参考图完全一致）
                RenderTransform = new RotateTransform(180),
            };
            var tg = new TransformGroup();
            tg.Children.Add(new SkewTransform(-20, 6));
            var tr = new TranslateTransform(0, 0);
            tg.Children.Add(tr);
            var cap = new Border {
                Width = w, Height = h, CornerRadius = new CornerRadius(2.6),
                Background = keyBg, BorderBrush = deskLineBrush, BorderThickness = new Thickness(1.05),
                Child = tb, RenderTransform = tg, Tag = tr,
            };
            Canvas.SetLeft(cap, x); Canvas.SetTop(cap, y);
            inputPad.Children.Add(cap);
            deskKeyCaps[id] = cap;
            deskKeyLabels[id] = tb;
            deskKeyCenters[id] = new Point(x + w * 0.44, y + h * 0.52);
        };

        // 顶排（离角色最近）：Space(左) | D | S | A
        addKey("Space", "", 115, 29, 28, 12.5, 7.0);
        addKey("D", "D", 146, 32, 16.5, 12.5, 8.6);
        addKey("S", "S", 165, 34, 16.5, 12.5, 8.6);
        addKey("A", "A", 184, 36, 16.5, 12.5, 8.6);

        // 中排：R | E | W | Q
        addKey("R", "R", 121, 44.5, 17, 13.5, 8.8);
        addKey("E", "E", 141, 46.5, 17, 13.5, 8.8);
        addKey("W", "W", 161, 48.5, 17, 13.5, 8.8);
        addKey("Q", "Q", 181, 50.5, 17, 13.5, 8.8);

        // 底排（离角色最远）：7 | 6 | 5 | 4 | 3 | 2 | 1
        string[] nums = { "7", "6", "5", "4", "3", "2", "1" };
        for (int i = 0; i < nums.Length; i++) {
            addKey(nums[i], nums[i], 113 + i * 11.4, 61.5 + i * 1.15, 10.2, 11.2, 6.8);
        }

        kbRestLocal = new Point(165, 42);
        kbTargetLocal = kbCurLocal = kbRestLocal;

        // 5. 构建连肩自然双臂的矢量图元（完全取原立绘衣袖/袖口/肤色/细描边，无缝融合）
        var sleeveBrush = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(1, 1) };
        sleeveBrush.GradientStops.Add(new GradientStop(sleeveCol, 0));
        sleeveBrush.GradientStops.Add(new GradientStop(sleeveShadeCol, 1));
        var skinBrush = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(0, 1) };
        skinBrush.GradientStops.Add(new GradientStop(skinCol, 0));
        skinBrush.GradientStops.Add(new GradientStop(skinShadeCol, 1));
        Brush cuffBrush = new SolidColorBrush(cuffCol);

        Func<Brush, Brush, double, System.Windows.Shapes.Path> mkPath = (fill, stroke, thick) => {
            var p = new System.Windows.Shapes.Path {
                Fill = fill,
                Stroke = stroke,
                StrokeThickness = thick,
                StrokeLineJoin = PenLineJoin.Round,
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round,
            };
            armOverlay.Children.Add(p);
            return p;
        };

        // 画面左侧（角色右臂 -> 握鼠标）
        leftSleevePath = mkPath(sleeveBrush, armOutlineBrush, 0.95);
        leftCuffPath = mkPath(cuffBrush, armOutlineBrush, 0.8);
        leftWristPath = mkPath(skinBrush, armOutlineBrush, 0.85);
        leftHandPath = mkPath(skinBrush, armOutlineBrush, 0.9);

        // 画面右侧（角色左臂 -> 敲键盘）
        rightSleevePath = mkPath(sleeveBrush, armOutlineBrush, 0.95);
        rightCuffPath = mkPath(cuffBrush, armOutlineBrush, 0.8);
        rightWristPath = mkPath(skinBrush, armOutlineBrush, 0.85);
        rightHandPath = mkPath(skinBrush, armOutlineBrush, 0.9);

        LayoutInputSyncPad();
        UpdateSimulatedHands(0);
    }

    // 计算二次贝塞尔曲线在 t 处的点与单位法线，生成自然锥形的二次元衣袖/手腕闭合路径
    static Point QuadBezier(Point p0, Point p1, Point p2, double t) {
        double u = 1.0 - t;
        return new Point(
            u * u * p0.X + 2 * u * t * p1.X + t * t * p2.X,
            u * u * p0.Y + 2 * u * t * p1.Y + t * t * p2.Y);
    }

    static Vector QuadNormal(Point p0, Point p1, Point p2, double t) {
        double dx = 2 * (1 - t) * (p1.X - p0.X) + 2 * t * (p2.X - p1.X);
        double dy = 2 * (1 - t) * (p1.Y - p0.Y) + 2 * t * (p2.Y - p1.Y);
        double len = Math.Sqrt(dx * dx + dy * dy);
        if (len < 0.001) return new Vector(0, -1);
        return new Vector(-dy / len, dx / len);
    }

    // 沿原曲线区间 [tStart, tEnd] 生成带圆润圆弧封口的少女弯曲衣袖/手腕，彻底告别方头硬矩形！
    static Geometry BuildCurvedTube(
        Point p0, Point p1, Point p2,
        double tStart, double tEnd,
        double rStart, double rMid, double rEnd,
        int steps, bool roundStart, bool roundEnd) {

        var leftPts = new Point[steps + 1];
        var rightPts = new Point[steps + 1];
        for (int i = 0; i <= steps; i++) {
            double u = (double)i / steps;
            double t = tStart + (tEnd - tStart) * u;
            Point c = QuadBezier(p0, p1, p2, t);
            Vector n = QuadNormal(p0, p1, p2, t);
            double r = (1 - u) * (1 - u) * rStart + 2 * (1 - u) * u * rMid + u * u * rEnd;
            leftPts[i] = new Point(c.X + n.X * r, c.Y + n.Y * r);
            rightPts[i] = new Point(c.X - n.X * r, c.Y - n.Y * r);
        }
        var fig = new PathFigure { StartPoint = leftPts[0], IsClosed = true };
        for (int i = 1; i <= steps; i++) fig.Segments.Add(new LineSegment(leftPts[i], true));

        // 末端圆润微弧封口（袖口柔和弧度）
        if (roundEnd) {
            Point cEnd = QuadBezier(p0, p1, p2, tEnd);
            Vector nEnd = QuadNormal(p0, p1, p2, tEnd);
            Vector fwdEnd = new Vector(nEnd.Y, -nEnd.X);
            Point tipEnd = new Point(cEnd.X + fwdEnd.X * (rEnd * 0.45), cEnd.Y + fwdEnd.Y * (rEnd * 0.45));
            fig.Segments.Add(new QuadraticBezierSegment(tipEnd, rightPts[steps], true));
        } else {
            fig.Segments.Add(new LineSegment(rightPts[steps], true));
        }

        for (int i = steps - 1; i >= 0; i--) fig.Segments.Add(new LineSegment(rightPts[i], true));

        // 起点圆润圆肩半圆封口（自然融进肩膀，绝无硬直切口）
        if (roundStart) {
            Point cStart = QuadBezier(p0, p1, p2, tStart);
            Vector nStart = QuadNormal(p0, p1, p2, tStart);
            Vector backStart = new Vector(-nStart.Y, nStart.X);
            Point capStart = new Point(cStart.X + backStart.X * (rStart * 0.95), cStart.Y + backStart.Y * (rStart * 0.95));
            fig.Segments.Add(new QuadraticBezierSegment(capStart, leftPts[0], true));
        }
        return new PathGeometry(new[] { fig });
    }

    // 柔美纤细的二次元五指小手（一体成型柔美手掌 + 自然修长手指轮廓，绝非粗黑香肠爪）
    static Geometry BuildAnimeHand(Point wrist, Vector dir, double scale, bool isMouseHand, bool mirrorX) {
        double len = Math.Sqrt(dir.X * dir.X + dir.Y * dir.Y);
        Vector fwd = len > 0.001 ? new Vector(dir.X / len, dir.Y / len) : new Vector(0, 1);
        Vector side = new Vector(-fwd.Y, fwd.X);
        if (mirrorX) side = new Vector(-side.X, -side.Y);

        Func<double, double, Point> pt = (s, f) => new Point(
            wrist.X + side.X * s * scale + fwd.X * f * scale,
            wrist.Y + side.Y * s * scale + fwd.Y * f * scale);

        // 柔美小手坐标（s 为横向，f 为沿指尖前伸方向）：拇指微张 + 食/中/无名/小指柔和圆润一体成型
        double spread = isMouseHand ? 1.05 : 0.95;
        var fig = new PathFigure { StartPoint = pt(-4.2, -0.8), IsClosed = true };
        // 外侧手背 -> 小指
        fig.Segments.Add(new QuadraticBezierSegment(pt(-6.2 * spread, 3.8), pt(-5.8 * spread, 9.2), true));
        fig.Segments.Add(new QuadraticBezierSegment(pt(-5.2 * spread, 11.4), pt(-3.6 * spread, 9.8), true));
        // 无名指
        fig.Segments.Add(new QuadraticBezierSegment(pt(-3.2 * spread, 13.8), pt(-1.6 * spread, 13.6), true));
        fig.Segments.Add(new QuadraticBezierSegment(pt(-0.8 * spread, 12.0), pt(-0.6 * spread, 9.6), true));
        // 中指（最长）
        fig.Segments.Add(new QuadraticBezierSegment(pt(0.2 * spread, 15.2), pt(1.9 * spread, 14.8), true));
        fig.Segments.Add(new QuadraticBezierSegment(pt(2.4 * spread, 12.6), pt(2.4 * spread, 9.5), true));
        // 食指
        fig.Segments.Add(new QuadraticBezierSegment(pt(3.5 * spread, 14.2), pt(4.9 * spread, 13.4), true));
        fig.Segments.Add(new QuadraticBezierSegment(pt(5.2 * spread, 10.2), pt(4.8 * spread, 6.8), true));
        // 拇指（自然微张轻扶鼠标/键侧）
        fig.Segments.Add(new QuadraticBezierSegment(pt(7.6 * spread, 7.6), pt(8.1 * spread, 5.4), true));
        fig.Segments.Add(new QuadraticBezierSegment(pt(7.2 * spread, 2.4), pt(4.4, -0.8), true));

        return new PathGeometry(new[] { fig });
    }

    Point DeskLocalToStage(Point local) {
        return new Point(
            padLeft + (local.X - inputPad.Width * 0.5) * padScale + inputPad.Width * 0.5,
            padTop + local.Y * padScale);
    }

    void UpdateSingleArm(
        Point shoulder, Point target, double elbowBowDir, double armScale,
        bool isMouseHand, bool mirrorHand,
        System.Windows.Shapes.Path sleevePath, System.Windows.Shapes.Path cuffPath,
        System.Windows.Shapes.Path wristPath, System.Windows.Shapes.Path handPath) {

        Vector delta = target - shoulder;
        double dist = Math.Max(14.0, Math.Sqrt(delta.X * delta.X + delta.Y * delta.Y));
        Vector unit = new Vector(delta.X / dist, delta.Y / dist);
        Vector perp = new Vector(-unit.Y, unit.X);

        // 肘部明显自然向外侧柔和弯折，形成少女双臂从窄肩自然垂弯再前伸搭桌的优美弧线
        double bow = Math.Min(24.0 * armScale, dist * 0.36);
        Point elbow = new Point(
            shoulder.X + delta.X * 0.46 + perp.X * elbowBowDir * bow,
            shoulder.Y + delta.Y * 0.56 + perp.Y * elbowBowDir * bow + 5.5 * armScale);

        // 真正沿 shoulder -> elbow -> target 同一条优美弧线分段绘制衣袖、袖口饰带与纤细手腕
        double rShoulder = 5.8 * armScale;
        double rMid = 5.2 * armScale;
        double rCuff = 6.5 * armScale;
        sleevePath.Data = BuildCurvedTube(shoulder, elbow, target, 0.0, 0.72, rShoulder, rMid, rCuff, 14, true, true);
        cuffPath.Data = BuildCurvedTube(shoulder, elbow, target, 0.66, 0.73, rCuff * 0.94, rCuff * 0.98, rCuff * 1.02, 5, false, true);
        wristPath.Data = BuildCurvedTube(shoulder, elbow, target, 0.72, 0.94, 3.8 * armScale, 3.3 * armScale, 3.1 * armScale, 6, false, false);

        // 柔美二次元五指小手顺着前臂切线自然延展搭在鼠标/键帽上
        Point cuffCenter = QuadBezier(shoulder, elbow, target, 0.72);
        Point wristEnd = QuadBezier(shoulder, elbow, target, 0.94);
        Vector handDir = new Vector(target.X - cuffCenter.X, target.Y - cuffCenter.Y);
        handPath.Data = BuildAnimeHand(wristEnd, handDir, armScale * 0.90, isMouseHand, mirrorHand);
    }

    void UpdateSimulatedHands(double breathOffset) {
        if (leftSleevePath == null || rightSleevePath == null || actors.Count == 0) return;
        var host = actors[0];
        var cfg = GetDeskConfig(host);

        double pLeft = host.Anchor.X - host.Portrait.Width * 0.5;
        double pTop = host.Anchor.Y - host.Portrait.Height * 0.5;
        double armScale = Math.Max(0.75, Math.Min(1.65, padScale * 0.92));

        // 1. 画面左侧（角色右肩 -> 鼠标手）
        Point shLeft = new Point(
            pLeft + host.Portrait.Width * cfg.shoulderLeftX,
            pTop + host.Portrait.Height * cfg.shoulderY);
        Point mouseTargetLocal = new Point(
            60 + mouseOffsetX,
            40 + mouseOffsetY + mousePressDepth * 2.4 + breathOffset * 0.35);
        Point mouseTargetStage = DeskLocalToStage(mouseTargetLocal);
        UpdateSingleArm(shLeft, mouseTargetStage, 1.0, armScale, true, false,
            leftSleevePath, leftCuffPath, leftWristPath, leftHandPath);

        // 2. 画面右侧（角色左肩 -> 键盘手：待机自然搭在键区上方，敲键时灵动下压精准击键）
        Point shRight = new Point(
            pLeft + host.Portrait.Width * cfg.shoulderRightX,
            pTop + host.Portrait.Height * cfg.shoulderY);
        double tapLift = kbPressDepth > 0.05 ? (-3.2 + kbPressDepth * 6.2) : (breathOffset * 0.5);
        Point kbTargetStage = DeskLocalToStage(new Point(kbCurLocal.X, kbCurLocal.Y - 4.0 + tapLift));
        UpdateSingleArm(shRight, kbTargetStage, -1.0, armScale, false, true,
            rightSleevePath, rightCuffPath, rightWristPath, rightHandPath);
    }

    // 桌沿贴在角色腰际/胸下（waistY），露出完整可爱的头、领口、胸口与双肩，并沿 2.5D 桌沿斜边裁切腰以下部分
    void LayoutInputSyncPad() {
        if (inputPad == null || armOverlay == null) return;
        bool active = inputSync && !preview && audition == null && actors.Count > 0;
        inputPad.Visibility = active ? Visibility.Visible : Visibility.Collapsed;
        armOverlay.Visibility = active ? Visibility.Visible : Visibility.Collapsed;
        foreach (var a in actors) {
            if (!active) a.Portrait.Clip = null;
        }
        if (!active) return;

        var host = actors[0];
        if (host.Person != null && host.Person.id != padActorId) RebuildInputSyncPadVisuals();

        var cfg = GetDeskConfig(host);
        padScale = Math.Max(0.75, Math.Min(1.38, host.Portrait.Width / 192.0));
        inputPad.RenderTransformOrigin = new Point(0.5, 0.0);
        inputPad.RenderTransform = new ScaleTransform(padScale, padScale);

        double portraitTop = host.Anchor.Y - host.Portrait.Height * 0.5;
        double waistScreenY = portraitTop + host.Portrait.Height * cfg.waistY;
        padTop = waistScreenY - 24 * padScale;

        double faceScreenX = (host.Anchor.X - host.Portrait.Width * 0.5) + host.Portrait.Width * cfg.faceCenterX;
        double halfScaled = inputPad.Width * padScale * 0.5;
        double minLeft = halfScaled - inputPad.Width * 0.5 + 4;
        double maxLeft = Width - halfScaled - inputPad.Width * 0.5 - 4;
        padLeft = faceScreenX - inputPad.Width * 0.52;
        if (maxLeft >= minLeft) padLeft = Math.Max(minLeft, Math.Min(maxLeft, padLeft));
        padTop = Math.Max(8, Math.Min(Height - inputPad.Height * padScale - 2, padTop));
        Canvas.SetLeft(inputPad, padLeft);
        Canvas.SetTop(inputPad, padTop);

        // 沿 2.5D 桌沿后缘做斜边裁切：完整保留头、领口、胸口与双肩，干净遮住桌下裙摆与双腿
        double relYLeft = Math.Max(8, (padTop + 17 * padScale) - portraitTop);
        double relYRight = Math.Max(8, (padTop + 33 * padScale) - portraitTop);
        double w = host.Portrait.Width;
        var clipFig = new PathFigure { StartPoint = new Point(0, 0), IsClosed = true };
        clipFig.Segments.Add(new LineSegment(new Point(w, 0), true));
        clipFig.Segments.Add(new LineSegment(new Point(w, relYRight), true));
        clipFig.Segments.Add(new LineSegment(new Point(0, relYLeft), true));
        host.Portrait.Clip = new PathGeometry(new[] { clipFig });
    }

    // 开启键鼠同步模式：自动置顶，关闭散步、特殊动作与语音，专心进入桌前键鼠同步状态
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
        UpdateSimulatedHands(0);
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
        Color txt = ParseColor(theme != null ? theme.text : "#5E354E", Color.FromRgb(94, 53, 78));
        Brush activeBg = new SolidColorBrush(accent);
        Brush normalBg = Brushes.White;
        Brush activeFg = Brushes.White;
        Brush normalFg = new SolidColorBrush(MixColor(txt, Color.FromRgb(45, 38, 46), 0.45));

        var activeDeskKeys = new HashSet<string>();
        bool anyKeyDown = false;
        bool anyKeyEdge = false;
        Point latestKeyCenter = kbTargetLocal;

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
            kbTargetLocal = latestKeyCenter;
            kbPressDepth = Math.Min(1.0, kbPressDepth + safeDt * 22.0);
        } else {
            kbPressDepth = Math.Max(0.0, kbPressDepth - safeDt * 11.0);
            if (kbPressDepth < 0.05) kbTargetLocal = kbRestLocal;
        }

        double handFollow = 1.0 - Math.Exp(-safeDt / 0.032);
        kbCurLocal = new Point(
            kbCurLocal.X + (kbTargetLocal.X - kbCurLocal.X) * handFollow,
            kbCurLocal.Y + (kbTargetLocal.Y - kbCurLocal.Y) * handFollow);

        // 鼠标左右键高亮与按压
        bool mLeft = (GetAsyncKeyState(0x01) & 0x8000) != 0;
        bool mRight = (GetAsyncKeyState(0x02) & 0x8000) != 0;
        bool mLeftEdge = mLeft && !prevKeyDown[0x01];
        bool mRightEdge = mRight && !prevKeyDown[0x02];
        prevKeyDown[0x01] = mLeft;
        prevKeyDown[0x02] = mRight;
        if (mouseLeftBtn != null) mouseLeftBtn.Background = mLeft ? activeBg : Brushes.White;
        if (mouseRightBtn != null) mouseRightBtn.Background = mRight ? activeBg : Brushes.White;
        if (mLeft || mRight) mousePressDepth = Math.Min(1.0, mousePressDepth + safeDt * 22.0);
        else mousePressDepth = Math.Max(0.0, mousePressDepth - safeDt * 12.0);

        NativePoint cur;
        if (GetCursorPos(out cur)) {
            if (hasLastCursor) {
                double dx = cur.X - lastCursorPos.X;
                double dy = cur.Y - lastCursorPos.Y;
                mouseOffsetX = Math.Max(-8.5, Math.Min(8.5, mouseOffsetX * 0.90 - dx * 0.07));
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
            syncHeadBounce = 0.72;
            syncHeadTilt = (latestKeyCenter.X - 158) * 0.014;
        }
        if (!pressed && !ContextMenu.IsOpen && (mLeftEdge || mRightEdge)) {
            syncHeadBounce = Math.Max(syncHeadBounce, 0.55);
            syncHeadTilt = -0.32;
        }

        UpdateSimulatedHands(Math.Sin(syncAnimPhase * 2.5) * 1.1);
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
                LayoutInputSyncPad();
                UpdateSimulatedHands(0);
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
