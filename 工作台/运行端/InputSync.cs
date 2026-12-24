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
using ShapePath = System.Windows.Shapes.Path;

// 专属立绘键鼠同步动作模组（v13 精巧比例与全曲线丝滑融合引擎）：
// 1. 仅限单人模式开启，组队模式下点击自动拦截并弹出明确提示；
// 2. 0.79x 精巧比例圆角 2.5D 右沉桌面 + 单应性透视投影 18 键倒置键盘（含 Shift / Ctrl / F / Space）；
// 3. 标准 2D 双骨圆交点 IK 短弯肘手臂 + 柳叶高光袖套 + 流线 V 字护腕 + 二次 B 样条连体无缝手套与 3/4 俯视五指手；
// 4. 底层柔和钟形斗篷背衬与顶层纯净翻领前景遮罩同步桌面后沿斜线裁切，彻底消除肩部撕裂与越界。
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
        public string armStyle { get; set; }
        public bool hasDeskModel { get; set; }
        public string collarAsset { get; set; }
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
        public string skinLine { get; set; }
        public string sleeveColor { get; set; }
        public string sleeveShade { get; set; }
        public string sleeveHi { get; set; }
        public string sleeveLine { get; set; }
        public string cuffColor { get; set; }
        public string cuffHi { get; set; }
        public string cuffDark { get; set; }
        public string cuffLine { get; set; }
        public string gloveColor { get; set; }
        public string gloveShade { get; set; }
        public string gloveLine { get; set; }
        public string outlineColor { get; set; }
    }

    sealed class DeskKeyVisual {
        public ShapePath CapPath;
        public TextBlock LabelText;
        public Geometry NormalGeom;
        public Geometry PressedGeom;
        public MatrixTransform NormalMatrix;
        public MatrixTransform PressedMatrix;
        public TransformGroup LabelGroup;
        public Point LocalCenter;
    }

    sealed class ArmLimbVisuals {
        public ShapePath UpperSkinFill, UpperSkinShade, UpperSkinStroke;
        public ShapePath SleeveFill, SleeveShade, SleeveHi, SleeveStroke;
        public ShapePath ForeGloveFill, ForeGloveShade, ForeGloveStroke, ForeCreases;
        public ShapePath CuffMid, CuffHi, CuffDark, CuffStroke;
        public ShapePath ShadowBand, ShadowPalm;
    }

    const double DeskBaseSize = 698.88;
    const double DeskTexW = 580.0;
    const double DeskTexH = 175.0;

    bool inputSync;
    bool hasTopmostBackup;
    bool topmostBeforeSync;
    double syncLeftArm;
    double syncRightArm;
    double syncHeadBounce;
    double syncHeadTilt;
    readonly bool[] prevKeyDown = new bool[256];

    Dictionary<string, DeskModuleConfig> deskModules = new Dictionary<string, DeskModuleConfig>();

    // 图层：斗篷底衬(Z=-1) -> Live2D角色(Z=0) -> 2.5D书桌键鼠(Z=5) -> 连体双臂(Z=6) -> 纯净翻领遮罩(Z=7)
    Canvas capeUnderlay;
    Canvas inputPad;
    Canvas armOverlay;
    Image collarOverlay;
    string padActorId = "";
    string loadedCollarPath = "";

    double[,] deskHomography;
    Point[] currentDeskQuad;
    Geometry currentDeskTopClip;

    readonly Dictionary<string, DeskKeyVisual> deskKeys = new Dictionary<string, DeskKeyVisual>();
    ShapePath mouseBodyPath, mouseLeftBtnPath, mouseRightBtnPath, mouseDividerPath, mouseWheelPath;
    ArmLimbVisuals leftArmVis, rightArmVis;

    double mouseOffsetX, mouseOffsetY;
    NativePoint lastCursorPos;
    bool hasLastCursor;

    Point kbRestLocal = new Point(390.0, 78.5);
    Point kbTargetLocal = new Point(390.0, 78.5);
    Point kbCurLocal = new Point(390.0, 78.5);
    double kbPressDepth;
    double mousePressDepth;
    double syncAnimPhase;

    // 虚拟键码 -> 18 键倒置透视键盘精准映射（含独立 Shift / Ctrl / F / Space）
    static readonly Dictionary<int, string> VkToDeskKey = new Dictionary<int, string> {
        { 0x20, "Space" }, { 0x0D, "Space" }, { 0x12, "Space" }, { 0xA4, "Space" }, { 0xA5, "Space" },
        { 0x10, "Shift" }, { 0xA0, "Shift" }, { 0xA1, "Shift" },
        { 0x11, "Ctrl" }, { 0xA2, "Ctrl" }, { 0xA3, "Ctrl" },
        { 0x46, "F" }, { 0x47, "F" }, { 0x48, "F" }, { 0x4A, "F" }, { 0x4B, "F" }, { 0x4C, "F" }, { 0x56, "F" }, { 0x42, "F" }, { 0x4E, "F" }, { 0x4D, "F" },
        { 0x44, "D" }, { 0x43, "D" }, { 0x27, "D" },
        { 0x53, "S" }, { 0x58, "S" }, { 0x28, "S" },
        { 0x41, "A" }, { 0x5A, "A" }, { 0x14, "A" }, { 0x25, "A" },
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

    void NotifyInputSyncSingleOnly(string msg) {
        if (actors.Count > 0) {
            subtitleActor = actors[0];
            PositionSubtitle();
        }
        Say(msg);
        if (!testingSettings && !preview && preferences != null && preferences.IsVisible) {
            MessageBox.Show(preferences, msg, Title, MessageBoxButton.OK, MessageBoxImage.Information);
        }
    }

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
            armStyle = "full_sleeve",
            hasDeskModel = false,
            collarAsset = "",
            chinY = 0.362, waistY = 0.456, faceCenterX = 0.506, faceWidth = 0.265, eyeY = 0.252,
            shoulderLeftX = 0.4602, shoulderRightX = 0.5614, shoulderY = 0.3814,
            skinColor = "#FDEAE0", skinShade = "#F0D2C5", skinLine = "#8C5358",
            sleeveColor = "#F8A3C2", sleeveShade = "#E482A6", sleeveHi = "#FFD0E2", sleeveLine = "#843E55",
            cuffColor = "#EAB842", cuffHi = "#FBE07A", cuffDark = "#C58E26", cuffLine = "#7D5320",
            gloveColor = "#FDF3F9", gloveShade = "#E7D0E4", gloveLine = "#8D647A",
            outlineColor = "#8E5C70",
        };
    }

    void InitInputSyncPad() {
        LoadDeskModules();
        if (inputPad != null) return;

        capeUnderlay = new Canvas {
            Width = DeskBaseSize,
            Height = DeskBaseSize,
            IsHitTestVisible = false,
            ClipToBounds = false,
            Visibility = Visibility.Collapsed,
        };
        Panel.SetZIndex(capeUnderlay, -1);
        stage.Children.Add(capeUnderlay);

        inputPad = new Canvas {
            Width = DeskBaseSize,
            Height = DeskBaseSize,
            IsHitTestVisible = false,
            ClipToBounds = false,
            Visibility = Visibility.Collapsed,
        };
        Panel.SetZIndex(inputPad, 5);
        stage.Children.Add(inputPad);

        armOverlay = new Canvas {
            Width = DeskBaseSize,
            Height = DeskBaseSize,
            IsHitTestVisible = false,
            ClipToBounds = false,
            Visibility = Visibility.Collapsed,
        };
        Panel.SetZIndex(armOverlay, 6);
        stage.Children.Add(armOverlay);

        collarOverlay = new Image {
            IsHitTestVisible = false,
            SnapsToDevicePixels = true,
            Visibility = Visibility.Collapsed,
        };
        RenderOptions.SetBitmapScalingMode(collarOverlay, BitmapScalingMode.HighQuality);
        Panel.SetZIndex(collarOverlay, 7);
        stage.Children.Add(collarOverlay);

        RebuildInputSyncPadVisuals();
    }

    static Color MixColor(Color a, Color b, double ratio) {
        return Color.FromRgb(
            (byte)Math.Round(a.R * (1 - ratio) + b.R * ratio),
            (byte)Math.Round(a.G * (1 - ratio) + b.G * ratio),
            (byte)Math.Round(a.B * (1 - ratio) + b.B * ratio));
    }

    // 求解平面四点单应性矩阵 H (3x3)，将 (0,0)-(DW,DH) 精确透视映射到 2.5D 右沉桌面四边形
    static double[,] SolveHomography(Point[] src, Point[] dst) {
        double[,] m = new double[8, 9];
        for (int i = 0; i < 4; i++) {
            double x = src[i].X, y = src[i].Y, u = dst[i].X, v = dst[i].Y;
            int r0 = i * 2, r1 = i * 2 + 1;
            m[r0, 0] = x; m[r0, 1] = y; m[r0, 2] = 1;
            m[r0, 3] = 0; m[r0, 4] = 0; m[r0, 5] = 0;
            m[r0, 6] = -u * x; m[r0, 7] = -u * y; m[r0, 8] = u;

            m[r1, 0] = 0; m[r1, 1] = 0; m[r1, 2] = 0;
            m[r1, 3] = x; m[r1, 4] = y; m[r1, 5] = 1;
            m[r1, 6] = -v * x; m[r1, 7] = -v * y; m[r1, 8] = v;
        }
        for (int col = 0; col < 8; col++) {
            int piv = col;
            double best = Math.Abs(m[col, col]);
            for (int r = col + 1; r < 8; r++) {
                if (Math.Abs(m[r, col]) > best) { best = Math.Abs(m[r, col]); piv = r; }
            }
            if (piv != col) {
                for (int c = col; c <= 8; c++) {
                    double tmp = m[col, c]; m[col, c] = m[piv, c]; m[piv, c] = tmp;
                }
            }
            double div = m[col, col];
            if (Math.Abs(div) < 1e-12) continue;
            for (int c = col; c <= 8; c++) m[col, c] /= div;
            for (int r = 0; r < 8; r++) {
                if (r == col) continue;
                double f = m[r, col];
                for (int c = col; c <= 8; c++) m[r, c] -= f * m[col, c];
            }
        }
        return new double[,] {
            { m[0, 8], m[1, 8], m[2, 8] },
            { m[3, 8], m[4, 8], m[5, 8] },
            { m[6, 8], m[7, 8], 1.0 }
        };
    }

    static Point ProjectPt(double[,] H, double x, double y) {
        double w = H[2, 0] * x + H[2, 1] * y + H[2, 2];
        if (Math.Abs(w) < 1e-9) w = 1e-9;
        return new Point(
            (H[0, 0] * x + H[0, 1] * y + H[0, 2]) / w,
            (H[1, 0] * x + H[1, 1] * y + H[1, 2]) / w);
    }

    static Geometry BuildPolygonGeometry(IList<Point> pts, bool closed) {
        if (pts == null || pts.Count == 0) return Geometry.Empty;
        var fig = new PathFigure { StartPoint = pts[0], IsClosed = closed, IsFilled = closed };
        for (int i = 1; i < pts.Count; i++) fig.Segments.Add(new LineSegment(pts[i], true));
        var g = new PathGeometry(new[] { fig });
        return g;
    }

    Geometry BuildProjectedRoundedRect(double x, double y, double rw, double rh, double rad, int arcSteps) {
        double r = Math.Max(0.0, Math.Min(rad, Math.Min(rw, rh) * 0.48));
        var pts = new List<Point>(arcSteps * 4 + 4);
        double[] cx = { x + rw - r, x + rw - r, x + r, x + r };
        double[] cy = { y + r, y + rh - r, y + rh - r, y + r };
        double[] a0 = { -Math.PI * 0.5, 0.0, Math.PI * 0.5, Math.PI };
        for (int c = 0; c < 4; c++) {
            for (int i = 0; i <= arcSteps; i++) {
                double ang = a0[c] + (Math.PI * 0.5) * i / arcSteps;
                double lx = cx[c] + r * Math.Cos(ang);
                double ly = cy[c] + r * Math.Sin(ang);
                pts.Add(ProjectPt(deskHomography, lx, ly));
            }
        }
        return BuildPolygonGeometry(pts, true);
    }

    MatrixTransform BuildKeyLabelMatrix(double cx, double cy) {
        Point pc = ProjectPt(deskHomography, cx, cy);
        Point px = ProjectPt(deskHomography, cx - 1.0, cy);
        Point py = ProjectPt(deskHomography, cx, cy - 1.0);
        return new MatrixTransform(px.X - pc.X, px.Y - pc.Y, py.X - pc.X, py.Y - pc.Y, pc.X, pc.Y);
    }

    static ShapePath MakePath(Panel host, Brush fill, Brush stroke, double thickness) {
        var p = new ShapePath {
            Fill = fill,
            Stroke = stroke,
            StrokeThickness = thickness,
            StrokeLineJoin = PenLineJoin.Round,
            StrokeStartLineCap = PenLineCap.Round,
            StrokeEndLineCap = PenLineCap.Round,
        };
        host.Children.Add(p);
        return p;
    }

    // 二次 B 样条闭环细分，将多边形控制点转为处处 C1 光滑的流线轮廓
    static List<Point> PolySmooth(IList<Point> ctrlPts, int sub) {
        int m = ctrlPts.Count;
        var res = new List<Point>(m * sub);
        for (int i = 0; i < m; i++) {
            Point a = ctrlPts[i];
            Point b = ctrlPts[(i + 1) % m];
            Point c = ctrlPts[(i + 2) % m];
            Point m0 = new Point((a.X + b.X) * 0.5, (a.Y + b.Y) * 0.5);
            Point m1 = new Point((b.X + c.X) * 0.5, (b.Y + c.Y) * 0.5);
            for (int k = 0; k < sub; k++) {
                double u = (double)k / sub;
                double iu = 1.0 - u;
                res.Add(new Point(
                    iu * iu * m0.X + 2.0 * iu * u * b.X + u * u * m1.X,
                    iu * iu * m0.Y + 2.0 * iu * u * b.Y + u * u * m1.Y));
            }
        }
        return res;
    }

    static void EvalQuadBezier(Point p0, Point p1, Point p2, double t, out Point pos, out Vector tan, out Vector norm) {
        double u = 1.0 - t;
        pos = new Point(
            u * u * p0.X + 2.0 * u * t * p1.X + t * t * p2.X,
            u * u * p0.Y + 2.0 * u * t * p1.Y + t * t * p2.Y);
        double dx = 2.0 * u * (p1.X - p0.X) + 2.0 * t * (p2.X - p1.X);
        double dy = 2.0 * u * (p1.Y - p0.Y) + 2.0 * t * (p2.Y - p1.Y);
        double len = Math.Sqrt(dx * dx + dy * dy);
        if (len < 1e-6) {
            tan = new Vector(0.0, 1.0);
            norm = new Vector(-1.0, 0.0);
        } else {
            tan = new Vector(dx / len, dy / len);
            norm = new Vector(-dy / len, dx / len);
        }
    }

    // 标准 2D 双骨圆交点解析 IK：严格维持上臂与小臂 1:1 黄金比例并向外撑出圆润弯肘
    static Point SolveArmElbow(Point shoulder, Point wrist, double lUpper, double lFore, double outwardSign) {
        double dx = wrist.X - shoulder.X;
        double dy = wrist.Y - shoulder.Y;
        double d = Math.Sqrt(dx * dx + dy * dy);
        if (d < 1e-4) {
            return new Point(shoulder.X + outwardSign * lUpper * 0.7, shoulder.Y + lUpper * 0.7);
        }
        if (d > lUpper + lFore - 4.0) {
            double sc = (d + 4.0) / (lUpper + lFore);
            lUpper *= sc;
            lFore *= sc;
        }
        double minD = Math.Abs(lUpper - lFore) + 1.0;
        if (d < minD) d = minD;
        double a = (lUpper * lUpper - lFore * lFore + d * d) / (2.0 * d);
        double h = Math.Sqrt(Math.Max(0.0, lUpper * lUpper - a * a));
        double ux = dx / d, uy = dy / d;
        double px = shoulder.X + a * ux, py = shoulder.Y + a * uy;
        Point cand1 = new Point(px - h * uy, py + h * ux);
        Point cand2 = new Point(px + h * uy, py - h * ux);
        if (outwardSign < 0) return cand1.X < cand2.X ? cand1 : cand2;
        return cand1.X > cand2.X ? cand1 : cand2;
    }

    void RebuildInputSyncPadVisuals() {
        if (inputPad == null || armOverlay == null || capeUnderlay == null) return;
        capeUnderlay.Children.Clear();
        inputPad.Children.Clear();
        armOverlay.Children.Clear();
        deskKeys.Clear();

        Actor host = actors.Count > 0 ? actors[0] : null;
        padActorId = host != null && host.Person != null ? host.Person.id : "";
        var cfg = GetDeskConfig(host);
        bool isDetachedGlove = cfg.armStyle == "detached_glove";

        // 0. 加载纯净零发丝翻领前景遮罩（与角色同框对齐，盖住双臂肩根）
        string collarPath = !String.IsNullOrEmpty(cfg.collarAsset) ? System.IO.Path.Combine(home, cfg.collarAsset.Replace('/', System.IO.Path.DirectorySeparatorChar)) : "";
        if (!String.IsNullOrEmpty(collarPath) && File.Exists(collarPath)) {
            if (loadedCollarPath != collarPath) {
                try {
                    var bmp = new BitmapImage();
                    bmp.BeginInit();
                    bmp.CacheOption = BitmapCacheOption.OnLoad;
                    bmp.UriSource = new Uri(collarPath);
                    bmp.EndInit();
                    bmp.Freeze();
                    collarOverlay.Source = bmp;
                    loadedCollarPath = collarPath;
                } catch (Exception) {
                    collarOverlay.Source = null;
                    loadedCollarPath = "";
                }
            }
        } else {
            collarOverlay.Source = null;
            loadedCollarPath = "";
        }

        // 底层柔和钟形曲线浅紫斗篷背衬（消除拆臂腋下空洞，绝不穿过桌面后沿）
        if (isDetachedGlove) {
            const double k896 = DeskBaseSize / 896.0;
            var capePts = new List<Point>();
            capePts.Add(new Point(455.0 * k896, 332.0 * k896));
            for (int i = 0; i <= 18; i++) {
                double u = i / 18.0, iu = 1.0 - u;
                double bx = iu * iu * 402.0 + 2 * iu * u * 376.0 + u * u * 334.0;
                double by = iu * iu * 336.0 + 2 * iu * u * 420.0 + u * u * 560.0;
                capePts.Add(new Point(bx * k896, by * k896));
            }
            for (int i = 18; i >= 0; i--) {
                double u = i / 18.0, iu = 1.0 - u;
                double bx = iu * iu * 508.0 + 2 * iu * u * 534.0 + u * u * 576.0;
                double by = iu * iu * 336.0 + 2 * iu * u * 420.0 + u * u * 560.0;
                capePts.Add(new Point(bx * k896, by * k896));
            }
            var capeGrad = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(1, 0) };
            capeGrad.GradientStops.Add(new GradientStop(Color.FromRgb(214, 189, 226), 0.0));
            capeGrad.GradientStops.Add(new GradientStop(Color.FromRgb(196, 168, 212), 0.5));
            capeGrad.GradientStops.Add(new GradientStop(Color.FromRgb(214, 189, 226), 1.0));
            var capePath = MakePath(capeUnderlay, capeGrad, new SolidColorBrush(Color.FromRgb(139, 109, 152)), 1.4);
            capePath.Data = BuildPolygonGeometry(capePts, true);
        }

        // 1. 构建瘦高精致比例圆角 2.5D 右沉桌面与单应性矩阵（同步加大整体纵横比）
        double dxDesk = (cfg.faceCenterX - 0.506) * DeskBaseSize;
        double dyDesk = (cfg.waistY - 0.470) * DeskBaseSize;
        currentDeskQuad = new[] {
            new Point(166.0 + dxDesk, 294.0 + dyDesk),
            new Point(530.0 + dxDesk, 326.0 + dyDesk),
            new Point(515.0 + dxDesk, 424.0 + dyDesk),
            new Point(132.0 + dxDesk, 386.0 + dyDesk),
        };
        deskHomography = SolveHomography(
            new[] { new Point(0, 0), new Point(DeskTexW, 0), new Point(DeskTexW, DeskTexH), new Point(0, DeskTexH) },
            currentDeskQuad);

        Color deskLineCol = ParseColor(cfg.outlineColor, Color.FromRgb(142, 92, 112));
        Brush deskLineBrush = new SolidColorBrush(deskLineCol);

        // 四角二次贝塞尔微圆角导角（半径 8.0）
        var roundPts = new List<Point>(28);
        for (int i = 0; i < 4; i++) {
            Point pPrev = currentDeskQuad[(i + 3) % 4];
            Point pCur = currentDeskQuad[i];
            Point pNext = currentDeskQuad[(i + 1) % 4];
            Vector d1 = pPrev - pCur;
            Vector d2 = pNext - pCur;
            double l1 = Math.Max(1.0, d1.Length), l2 = Math.Max(1.0, d2.Length);
            Point a = new Point(pCur.X + d1.X / l1 * 8.0, pCur.Y + d1.Y / l1 * 8.0);
            Point b = new Point(pCur.X + d2.X / l2 * 8.0, pCur.Y + d2.Y / l2 * 8.0);
            for (int k = 0; k <= 5; k++) {
                double u = k / 5.0, iu = 1.0 - u;
                roundPts.Add(new Point(
                    iu * iu * a.X + 2 * iu * u * pCur.X + u * u * b.X,
                    iu * iu * a.Y + 2 * iu * u * pCur.Y + u * u * b.Y));
            }
        }
        currentDeskTopClip = BuildPolygonGeometry(roundPts, true);

        const double thick = 13.0;
        var frontPts = new[] {
            new Point(currentDeskQuad[3].X + 4.0, currentDeskQuad[3].Y),
            new Point(currentDeskQuad[2].X - 4.0, currentDeskQuad[2].Y),
            new Point(currentDeskQuad[2].X - 4.0, currentDeskQuad[2].Y + thick),
            new Point(currentDeskQuad[3].X + 4.0, currentDeskQuad[3].Y + thick),
        };
        var rightPts = new[] {
            new Point(currentDeskQuad[2].X - 3.0, currentDeskQuad[2].Y),
            new Point(currentDeskQuad[1].X, currentDeskQuad[1].Y + 2.0),
            new Point(currentDeskQuad[1].X, currentDeskQuad[1].Y + thick * 0.85),
            new Point(currentDeskQuad[2].X - 3.0, currentDeskQuad[2].Y + thick),
        };

        Color accent = ParseColor(theme != null ? theme.accent : "#C83A77", Color.FromRgb(238, 96, 145));
        Color bg = ParseColor(theme != null ? theme.bubbleBg : "#FFF8FB", Color.FromRgb(251, 241, 248));
        Brush frontBrush = new SolidColorBrush(MixColor(Color.FromRgb(182, 92, 128), accent, 0.18));
        Brush rightBrush = new SolidColorBrush(MixColor(Color.FromRgb(146, 68, 100), accent, 0.15));

        var frontSide = MakePath(inputPad, frontBrush, deskLineBrush, 2.2);
        frontSide.Data = BuildPolygonGeometry(frontPts, true);
        frontSide.Effect = new DropShadowEffect { BlurRadius = 14, ShadowDepth = 4, Opacity = 0.16, Color = Color.FromRgb(55, 32, 48) };

        var rightSide = MakePath(inputPad, rightBrush, deskLineBrush, 2.2);
        rightSide.Data = BuildPolygonGeometry(rightPts, true);

        var topGrad = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(0, 1) };
        topGrad.GradientStops.Add(new GradientStop(MixColor(Color.FromRgb(245, 230, 241), bg, 0.35), 0.0));
        topGrad.GradientStops.Add(new GradientStop(MixColor(Color.FromRgb(253, 242, 250), Colors.White, 0.35), 1.0));
        var topSurface = MakePath(inputPad, topGrad, deskLineBrush, 2.3);
        topSurface.Data = currentDeskTopClip;

        // 2. 左侧圆角透视鼠标垫与实时可滑动双键小鼠标
        var padPath = MakePath(inputPad, new SolidColorBrush(Color.FromRgb(186, 158, 192)), new SolidColorBrush(Color.FromRgb(146, 118, 152)), 2.1);
        padPath.Data = BuildProjectedRoundedRect(64.0, 20.0, 164.0, 128.0, 16.0, 5);

        mouseBodyPath = MakePath(inputPad, Brushes.White, deskLineBrush, 2.1);
        mouseLeftBtnPath = MakePath(inputPad, Brushes.Transparent, null, 0.0);
        mouseRightBtnPath = MakePath(inputPad, Brushes.Transparent, null, 0.0);
        mouseDividerPath = MakePath(inputPad, null, deskLineBrush, 1.85);
        mouseWheelPath = MakePath(inputPad, new SolidColorBrush(Color.FromRgb(238, 96, 145)), null, 0.0);

        // 3. 右侧 18 键 180° 倒置正对角色透视键盘（含 Space / F / D / S / A / Ctrl / R / E / W / Q / Shift / 7..1）
        Brush keyNormalBg = Brushes.White;
        Brush keyNormalFg = new SolidColorBrush(Color.FromRgb(88, 58, 76));
        FontFamily keyFont = new FontFamily("Microsoft YaHei UI");

        Action<string, double, double, double, double, double> addKey = delegate(string label, double kx, double ky, double kw, double kh, double fontSize) {
            var capPath = MakePath(inputPad, keyNormalBg, deskLineBrush, 2.0);
            Geometry gNorm = BuildProjectedRoundedRect(kx, ky, kw, kh, 6.5, 4);
            Geometry gPress = BuildProjectedRoundedRect(kx, ky + 3.0, kw, kh, 6.5, 4);
            capPath.Data = gNorm;

            var tb = new TextBlock {
                Text = label,
                FontFamily = keyFont,
                FontSize = fontSize,
                FontWeight = FontWeights.Bold,
                Foreground = keyNormalFg,
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center,
            };
            var box = new Grid { Width = kw, Height = kh, IsHitTestVisible = false };
            box.Children.Add(tb);

            MatrixTransform mNorm = BuildKeyLabelMatrix(kx + kw * 0.5, ky + kh * 0.5);
            MatrixTransform mPress = BuildKeyLabelMatrix(kx + kw * 0.5, ky + 3.0 + kh * 0.5);
            var tg = new TransformGroup();
            tg.Children.Add(new TranslateTransform(-kw * 0.5, -kh * 0.5));
            tg.Children.Add(mNorm);
            box.RenderTransform = tg;
            inputPad.Children.Add(box);

            deskKeys[label] = new DeskKeyVisual {
                CapPath = capPath,
                LabelText = tb,
                NormalGeom = gNorm,
                PressedGeom = gPress,
                NormalMatrix = mNorm,
                PressedMatrix = mPress,
                LabelGroup = tg,
                LocalCenter = new Point(kx + kw * 0.5, ky + kh * 0.5),
            };
        };

        // 顶排（近角色）：Space | F | D | S | A | Ctrl
        addKey("Space", 256.0, 22.0, 66.0, 30.0, 12.2);
        string[] topRow = { "F", "D", "S", "A" };
        for (int i = 0; i < topRow.Length; i++) addKey(topRow[i], 328.0 + i * 41.0, 22.0, 36.0, 30.0, 15.2);
        addKey("Ctrl", 494.0, 22.0, 52.0, 30.0, 12.2);

        // 中排：R | E | W | Q | Shift
        string[] midRow = { "R", "E", "W", "Q" };
        for (int i = 0; i < midRow.Length; i++) addKey(midRow[i], 306.0 + i * 42.0, 62.0, 37.0, 33.0, 15.4);
        addKey("Shift", 476.0, 62.0, 70.0, 33.0, 12.2);

        // 底排（近观众）：7 | 6 | 5 | 4 | 3 | 2 | 1
        string[] botRow = { "7", "6", "5", "4", "3", "2", "1" };
        for (int i = 0; i < botRow.Length; i++) addKey(botRow[i], 256.0 + i * 42.1, 108.0, 37.0, 29.0, 12.8);

        DeskKeyVisual wKey;
        if (deskKeys.TryGetValue("W", out wKey)) {
            kbRestLocal = wKey.LocalCenter;
            kbTargetLocal = kbCurLocal = kbRestLocal;
        }

        // 4. 构建前臂桌面接触软阴影层与分色描边双臂图元
        var shadowContainer = new Canvas { Width = DeskBaseSize, Height = DeskBaseSize, Clip = currentDeskTopClip };
        inputPad.Children.Add(shadowContainer);
        Brush shadowBrush = new SolidColorBrush(Color.FromArgb(46, 110, 65, 92));

        leftArmVis = CreateArmLimbVisuals(cfg, shadowContainer, shadowBrush);
        rightArmVis = CreateArmLimbVisuals(cfg, shadowContainer, shadowBrush);

        UpdateMouseGeometry(false, false);
        LayoutInputSyncPad();
        UpdateSimulatedHands(0.0);
    }

    ArmLimbVisuals CreateArmLimbVisuals(DeskModuleConfig cfg, Canvas shadowHost, Brush shadowBrush) {
        Brush skinFill = new SolidColorBrush(ParseColor(cfg.skinColor, Color.FromRgb(253, 234, 224)));
        Brush skinShade = new SolidColorBrush(ParseColor(cfg.skinShade, Color.FromRgb(240, 210, 197)));
        Brush skinLine = new SolidColorBrush(ParseColor(cfg.skinLine, Color.FromRgb(140, 83, 88)));

        Brush slvFill = new SolidColorBrush(ParseColor(cfg.sleeveColor, Color.FromRgb(248, 163, 194)));
        Brush slvShade = new SolidColorBrush(ParseColor(cfg.sleeveShade, Color.FromRgb(228, 130, 166)));
        Brush slvHi = new SolidColorBrush(ParseColor(cfg.sleeveHi, Color.FromRgb(255, 208, 226)));
        Brush slvLine = new SolidColorBrush(ParseColor(cfg.sleeveLine, Color.FromRgb(132, 62, 85)));

        Brush glvFill = new SolidColorBrush(ParseColor(cfg.gloveColor, Color.FromRgb(253, 243, 249)));
        Brush glvShade = new SolidColorBrush(ParseColor(cfg.gloveShade, Color.FromRgb(231, 208, 228)));
        Brush glvLine = new SolidColorBrush(ParseColor(cfg.gloveLine, Color.FromRgb(141, 100, 122)));

        Brush cuffMid = new SolidColorBrush(ParseColor(cfg.cuffColor, Color.FromRgb(234, 184, 66)));
        Brush cuffHi = new SolidColorBrush(ParseColor(cfg.cuffHi, Color.FromRgb(251, 224, 122)));
        Brush cuffDark = new SolidColorBrush(ParseColor(cfg.cuffDark, Color.FromRgb(197, 142, 38)));
        Brush cuffLine = new SolidColorBrush(ParseColor(cfg.cuffLine, Color.FromRgb(125, 83, 32)));

        var vis = new ArmLimbVisuals();
        vis.ShadowBand = MakePath(shadowHost, null, shadowBrush, 16.0);
        vis.ShadowPalm = MakePath(shadowHost, shadowBrush, null, 0.0);

        vis.UpperSkinFill = MakePath(armOverlay, skinFill, null, 0.0);
        vis.UpperSkinShade = MakePath(armOverlay, skinShade, null, 0.0);
        vis.UpperSkinStroke = MakePath(armOverlay, null, skinLine, 2.0);

        vis.SleeveFill = MakePath(armOverlay, slvFill, null, 0.0);
        vis.SleeveShade = MakePath(armOverlay, slvShade, null, 0.0);
        vis.SleeveHi = MakePath(armOverlay, slvHi, null, 0.0);
        vis.SleeveStroke = MakePath(armOverlay, null, slvLine, 2.1);

        vis.ForeGloveFill = MakePath(armOverlay, glvFill, null, 0.0);
        vis.ForeGloveShade = MakePath(armOverlay, glvShade, null, 0.0);
        vis.ForeGloveStroke = MakePath(armOverlay, null, glvLine, 2.0);
        vis.ForeCreases = MakePath(armOverlay, null, glvLine, 1.7);

        vis.CuffMid = MakePath(armOverlay, cuffMid, null, 0.0);
        vis.CuffHi = MakePath(armOverlay, cuffHi, null, 0.0);
        vis.CuffDark = MakePath(armOverlay, cuffDark, null, 0.0);
        vis.CuffStroke = MakePath(armOverlay, null, cuffLine, 1.95);
        return vis;
    }

    void UpdateMouseGeometry(bool leftDown, bool rightDown) {
        if (mouseBodyPath == null || deskHomography == null) return;
        double mx0 = 128.0 + mouseOffsetX * 2.2;
        double my0 = 54.0 + mouseOffsetY * 2.0 + mousePressDepth * 3.0;
        double mx1 = mx0 + 50.0;
        double my1 = my0 + 68.0;
        double mMid = mx0 + 25.0;
        // 鼠标按键区朝向远离角色的一侧（桌面纹理 y 增大方向），掌托靠近角色
        double mBtnTop = my1 - 26.0;

        Geometry bodyGeom = BuildProjectedRoundedRect(mx0, my0, 50.0, 68.0, 22.0, 6);
        mouseBodyPath.Data = bodyGeom;

        Color accent = ParseColor(theme != null ? theme.accent : "#EE6091", Color.FromRgb(238, 96, 145));
        Brush activeBrush = new SolidColorBrush(Color.FromRgb(238, 96, 145));
        if (theme != null && !String.IsNullOrEmpty(theme.accent)) activeBrush = new SolidColorBrush(accent);

        // 鼠标按键朝向观众侧：沿鼠标前进方向看，左键位于画面右半扇区，右键位于画面左半扇区
        if (leftDown) {
            var lClip = BuildPolygonGeometry(new[] {
                ProjectPt(deskHomography, mMid, mBtnTop),
                ProjectPt(deskHomography, mx1 + 2, mBtnTop),
                ProjectPt(deskHomography, mx1 + 2, my1 + 2),
                ProjectPt(deskHomography, mMid, my1 + 2),
            }, true);
            mouseLeftBtnPath.Fill = activeBrush;
            mouseLeftBtnPath.Data = Geometry.Combine(bodyGeom, lClip, GeometryCombineMode.Intersect, null);
        } else {
            mouseLeftBtnPath.Data = Geometry.Empty;
        }

        if (rightDown) {
            var rClip = BuildPolygonGeometry(new[] {
                ProjectPt(deskHomography, mx0 - 2, mBtnTop),
                ProjectPt(deskHomography, mMid, mBtnTop),
                ProjectPt(deskHomography, mMid, my1 + 2),
                ProjectPt(deskHomography, mx0 - 2, my1 + 2),
            }, true);
            mouseRightBtnPath.Fill = activeBrush;
            mouseRightBtnPath.Data = Geometry.Combine(bodyGeom, rClip, GeometryCombineMode.Intersect, null);
        } else {
            mouseRightBtnPath.Data = Geometry.Empty;
        }

        var divGroup = new GeometryGroup();
        divGroup.Children.Add(new LineGeometry(ProjectPt(deskHomography, mx0 + 1.0, mBtnTop), ProjectPt(deskHomography, mx1 - 1.0, mBtnTop)));
        divGroup.Children.Add(new LineGeometry(ProjectPt(deskHomography, mMid, mBtnTop), ProjectPt(deskHomography, mMid, my1 - 1.0)));
        mouseDividerPath.Data = divGroup;
        mouseWheelPath.Data = BuildProjectedRoundedRect(mMid - 2.2, mBtnTop - 5.5, 4.4, 10.5, 2.0, 3);
    }

    // 生成柔美锥形上臂/衣袖分段几何（含二段阴影、柳叶高光与圆弧封口）
    static void BuildTaperedLimbGeoms(
        Point p0, Point p1, Point p2,
        double t0, double t1, int steps,
        Func<double, double> radiusFn,
        bool roundTop, double arcTop, bool roundBot, double arcBot, bool withLeafHi,
        out Geometry mainGeom, out Geometry shadeGeom, out Geometry hiGeom, out Geometry strokeGeom) {

        var pos = new Point[steps + 1];
        var tan = new Vector[steps + 1];
        var norm = new Vector[steps + 1];
        var rad = new double[steps + 1];
        var leftPts = new Point[steps + 1];
        var rightPts = new Point[steps + 1];
        var midShade = new Point[steps + 1];

        for (int i = 0; i <= steps; i++) {
            double u = (double)i / steps;
            double t = t0 + (t1 - t0) * u;
            EvalQuadBezier(p0, p1, p2, t, out pos[i], out tan[i], out norm[i]);
            rad[i] = radiusFn(u);
            leftPts[i] = new Point(pos[i].X + norm[i].X * rad[i], pos[i].Y + norm[i].Y * rad[i]);
            rightPts[i] = new Point(pos[i].X - norm[i].X * rad[i], pos[i].Y - norm[i].Y * rad[i]);
            midShade[i] = new Point(pos[i].X + norm[i].X * (rad[i] * 0.25), pos[i].Y + norm[i].Y * (rad[i] * 0.25));
        }

        var topCap = new List<Point>();
        if (roundTop) {
            for (int k = 11; k >= 1; k--) {
                double ang = Math.PI * k / 12.0;
                topCap.Add(new Point(
                    pos[0].X + norm[0].X * (rad[0] * Math.Cos(ang)) - tan[0].X * (rad[0] * 0.92 * Math.Sin(ang)),
                    pos[0].Y + norm[0].Y * (rad[0] * Math.Cos(ang)) - tan[0].Y * (rad[0] * 0.92 * Math.Sin(ang))));
            }
        } else if (Math.Abs(arcTop) > 1e-4) {
            for (int k = 9; k >= 1; k--) {
                double ang = Math.PI * k / 10.0;
                topCap.Add(new Point(
                    pos[0].X + norm[0].X * (rad[0] * Math.Cos(ang)) + tan[0].X * (arcTop * Math.Sin(ang)),
                    pos[0].Y + norm[0].Y * (rad[0] * Math.Cos(ang)) + tan[0].Y * (arcTop * Math.Sin(ang))));
            }
        }

        var botCap = new List<Point>();
        if (roundBot) {
            for (int k = 1; k <= 11; k++) {
                double ang = Math.PI * k / 12.0;
                botCap.Add(new Point(
                    pos[steps].X + norm[steps].X * (rad[steps] * Math.Cos(ang)) + tan[steps].X * (rad[steps] * 0.90 * Math.Sin(ang)),
                    pos[steps].Y + norm[steps].Y * (rad[steps] * Math.Cos(ang)) + tan[steps].Y * (rad[steps] * 0.90 * Math.Sin(ang))));
            }
        } else if (Math.Abs(arcBot) > 1e-4) {
            for (int k = 1; k <= 9; k++) {
                double ang = Math.PI * k / 10.0;
                botCap.Add(new Point(
                    pos[steps].X + norm[steps].X * (rad[steps] * Math.Cos(ang)) + tan[steps].X * (arcBot * Math.Sin(ang)),
                    pos[steps].Y + norm[steps].Y * (rad[steps] * Math.Cos(ang)) + tan[steps].Y * (arcBot * Math.Sin(ang))));
            }
        }

        var polyMain = new List<Point>(leftPts.Length + botCap.Count + rightPts.Length + topCap.Count);
        polyMain.AddRange(leftPts);
        polyMain.AddRange(botCap);
        for (int i = steps; i >= 0; i--) polyMain.Add(rightPts[i]);
        polyMain.AddRange(topCap);
        mainGeom = BuildPolygonGeometry(polyMain, true);

        var polyShade = new List<Point>(midShade.Length + botCap.Count + rightPts.Length);
        polyShade.AddRange(midShade);
        polyShade.AddRange(botCap);
        for (int i = steps; i >= 0; i--) polyShade.Add(rightPts[i]);
        shadeGeom = BuildPolygonGeometry(polyShade, true);

        if (withLeafHi) {
            var hiPtsA = new List<Point>(14);
            var hiPtsB = new List<Point>(14);
            for (int i = 0; i < 14; i++) {
                double w = i / 13.0;
                double uu = 0.14 + 0.72 * w;
                double tt = t0 + (t1 - t0) * uu;
                Point pS; Vector tS, nS;
                EvalQuadBezier(p0, p1, p2, tt, out pS, out tS, out nS);
                double rS = radiusFn(uu);
                double leaf = Math.Sin(Math.PI * w);
                hiPtsA.Add(new Point(pS.X + nS.X * (rS * (0.48 + 0.16 * leaf)), pS.Y + nS.Y * (rS * (0.48 + 0.16 * leaf))));
                hiPtsB.Add(new Point(pS.X + nS.X * (rS * (0.48 - 0.16 * leaf)), pS.Y + nS.Y * (rS * (0.48 - 0.16 * leaf))));
            }
            for (int i = hiPtsB.Count - 1; i >= 0; i--) hiPtsA.Add(hiPtsB[i]);
            hiGeom = BuildPolygonGeometry(hiPtsA, true);
        } else {
            hiGeom = Geometry.Empty;
        }

        strokeGeom = mainGeom;
    }

    // 全圆角流线型环抱式金色 V 字护腕（二次 B 样条三面立体着色）
    static void BuildCurvedVCuffGeoms(Point center, Vector tan, Vector norm, double radius,
        out Geometry midGeom, out Geometry hiGeom, out Geometry darkGeom) {

        double r = radius + 1.2;
        Func<double, double, Point> pt = delegate(double nMul, double tMul) {
            return new Point(center.X + norm.X * nMul + tan.X * tMul, center.Y + norm.Y * nMul + tan.Y * tMul);
        };
        var outerCtrl = new[] {
            pt(r, -3.8), pt(r * 0.45, -2.2), pt(0.0, -1.2), pt(-r * 0.45, -2.2), pt(-r, -3.8),
            pt(-(r + 0.5), 2.6), pt(-r * 0.5, 5.8), pt(0.0, 9.8), pt(r * 0.5, 5.8), pt(r + 0.5, 2.6),
        };
        var hiCtrl = new[] {
            pt(r, -3.6), pt(r * 0.4, -2.0), pt(0.0, -1.0), pt(0.0, 9.2), pt(r * 0.5, 5.5), pt(r + 0.3, 2.4),
        };
        var darkCtrl = new[] {
            pt(0.0, -1.0), pt(-r * 0.4, -2.0), pt(-r, -3.6), pt(-(r + 0.3), 2.4), pt(-r * 0.5, 5.5), pt(0.0, 9.2),
        };
        midGeom = BuildPolygonGeometry(PolySmooth(outerCtrl, 5), true);
        hiGeom = BuildPolygonGeometry(PolySmooth(hiCtrl, 4), true);
        darkGeom = BuildPolygonGeometry(PolySmooth(darkCtrl, 4), true);
    }

    // 连体一气呵成白手套小臂 + 3/4 俯视五指小手（同一条光滑闭合曲线 + 手腕拼接均值平滑）
    static void BuildSeamlessGloveAndHandGeoms(
        Point f0, Point f1, Point f2, double handScale, bool isMouse,
        out Geometry outlineGeom, out Geometry shadeGeom, out Geometry creaseGeom) {

        const int armSteps = 17;
        var pos = new Point[armSteps + 1];
        var tan = new Vector[armSteps + 1];
        var norm = new Vector[armSteps + 1];
        var leftPts = new List<Point>(armSteps + 1);
        var rightPts = new List<Point>(armSteps + 1);

        for (int i = 0; i <= armSteps; i++) {
            double u = (double)i / armSteps;
            double t = 0.04 + 0.92 * u;
            EvalQuadBezier(f0, f1, f2, t, out pos[i], out tan[i], out norm[i]);
            double r = 9.5 - 3.6 * Math.Sin(0.55 * Math.PI * u) + 0.8 * (u * u * u);
            leftPts.Add(new Point(pos[i].X + norm[i].X * r, pos[i].Y + norm[i].Y * r));
            rightPts.Add(new Point(pos[i].X - norm[i].X * r, pos[i].Y - norm[i].Y * r));
        }

        var topCap = new List<Point>(7);
        const double r0 = 9.5;
        for (int k = 7; k >= 1; k--) {
            double ang = Math.PI * k / 8.0;
            topCap.Add(new Point(
                pos[0].X + norm[0].X * (r0 * Math.Cos(ang)) - tan[0].X * (r0 * 0.85 * Math.Sin(ang)),
                pos[0].Y + norm[0].Y * (r0 * Math.Cos(ang)) - tan[0].Y * (r0 * 0.85 * Math.Sin(ang))));
        }

        Point w = pos[armSteps];
        Vector f = tan[armSteps];
        Vector n = norm[armSteps];
        double rEnd = 9.5 - 3.6 * Math.Sin(0.55 * Math.PI) + 0.8;
        // 手腕衔接点横向宽度与小臂腕端半径严格一致，杜绝衔接处台阶缺口
        double wristLat = rEnd / handScale;
        Func<double, double, Point> pt = delegate(double sLat, double fLen) {
            return new Point(
                w.X + n.X * (sLat * handScale) + f.X * (fLen * handScale),
                w.Y + n.Y * (sLat * handScale) + f.Y * (fLen * handScale));
        };

        Point[] handCtrl;
        Point[] shCtrl;
        Point[,] creases;

        if (isMouse) {
            handCtrl = new[] {
                pt(-wristLat, 1.2), pt(-6.6, 5.4), pt(-7.2, 11.4),
                pt(-5.0, 10.4), pt(-4.6, 15.8), pt(-2.5, 13.2),
                pt(-1.1, 18.6), pt(1.1, 14.0), pt(3.1, 18.2),
                pt(5.0, 12.2), pt(8.2, 10.6), pt(7.0, 5.2), pt(wristLat, 1.2),
            };
            shCtrl = new[] {
                new Point(pos[2].X + norm[2].X * 8.6, pos[2].Y + norm[2].Y * 8.6),
                new Point(pos[8].X + norm[8].X * 6.8, pos[8].Y + norm[8].Y * 6.8),
                new Point(w.X + n.X * 5.8, w.Y + n.Y * 5.8),
                pt(-7.4, 6.2), pt(-6.8, 13.0), pt(-2.4, 13.6), pt(-1.8, 4.0),
                new Point(w.X + n.X * 1.4, w.Y + n.Y * 1.4),
                new Point(pos[8].X + norm[8].X * 1.8, pos[8].Y + norm[8].Y * 1.8),
                new Point(pos[2].X + norm[2].X * 2.2, pos[2].Y + norm[2].Y * 2.2),
            };
            creases = new[,] {
                { pt(-5.3, 10.8), pt(-4.8, 7.0) },
                { pt(-2.5, 13.6), pt(-2.1, 8.8) },
                { pt(1.1, 14.8), pt(1.3, 9.8) },
                { pt(4.8, 12.4), pt(4.1, 7.8) },
            };
        } else {
            handCtrl = new[] {
                pt(-wristLat, 1.2), pt(-6.8, 5.6), pt(-8.0, 10.6),
                pt(-4.7, 11.6), pt(-3.0, 18.2), pt(-0.8, 13.6),
                pt(1.0, 17.6), pt(2.9, 13.2), pt(4.7, 15.2),
                pt(6.0, 10.6), pt(7.4, 11.6), pt(6.8, 5.2), pt(wristLat, 1.2),
            };
            shCtrl = new[] {
                new Point(pos[2].X - norm[2].X * 8.6, pos[2].Y - norm[2].Y * 8.6),
                new Point(pos[8].X - norm[8].X * 6.8, pos[8].Y - norm[8].Y * 6.8),
                new Point(w.X - n.X * 5.8, w.Y - n.Y * 5.8),
                pt(7.2, 5.2), pt(6.6, 11.6), pt(1.8, 3.6),
                new Point(w.X - n.X * 1.4, w.Y - n.Y * 1.4),
                new Point(pos[8].X - norm[8].X * 1.8, pos[8].Y - norm[8].Y * 1.8),
                new Point(pos[2].X - norm[2].X * 2.2, pos[2].Y - norm[2].Y * 2.2),
            };
            creases = new[,] {
                { pt(-4.7, 12.0), pt(-3.9, 7.8) },
                { pt(-0.9, 14.4), pt(-1.1, 9.6) },
                { pt(2.9, 14.0), pt(2.5, 9.0) },
                { pt(6.2, 11.2), pt(5.3, 7.2) },
            };
        }

        // 手掌轮廓改为从左腕端点到右腕端点的开放曲线（Chaikin 切角细分，端点严格插值），腕部处与小臂同切线连续，没有缺口
        Point leftEnd = leftPts[leftPts.Count - 1];
        Point rightEnd = rightPts[rightPts.Count - 1];
        var handOpen = new List<Point>();
        handOpen.Add(leftEnd);
        handOpen.Add(leftEnd);
        handOpen.Add(new Point(leftEnd.X + f.X * 3.0, leftEnd.Y + f.Y * 3.0));
        for (int i = handCtrl.Length - 2; i >= 1; i--) handOpen.Add(handCtrl[i]);
        handOpen.Add(new Point(rightEnd.X + f.X * 3.0, rightEnd.Y + f.Y * 3.0));
        handOpen.Add(rightEnd);
        handOpen.Add(rightEnd);
        for (int iter = 0; iter < 4; iter++) {
            var next = new List<Point>(handOpen.Count * 2);
            next.Add(handOpen[0]);
            for (int i = 0; i < handOpen.Count - 1; i++) {
                Point a0 = handOpen[i], b0 = handOpen[i + 1];
                next.Add(new Point(0.75 * a0.X + 0.25 * b0.X, 0.75 * a0.Y + 0.25 * b0.Y));
                next.Add(new Point(0.25 * a0.X + 0.75 * b0.X, 0.25 * a0.Y + 0.75 * b0.Y));
            }
            next.Add(handOpen[handOpen.Count - 1]);
            handOpen = next;
        }

        var full = new List<Point>(leftPts.Count + handOpen.Count + rightPts.Count + topCap.Count);
        full.AddRange(leftPts);
        for (int i = 1; i < handOpen.Count - 1; i++) full.Add(handOpen[i]);
        for (int i = rightPts.Count - 1; i >= 0; i--) full.Add(rightPts[i]);
        full.AddRange(topCap);
        var smoothed = full;

        outlineGeom = BuildPolygonGeometry(smoothed, true);
        shadeGeom = BuildPolygonGeometry(PolySmooth(shCtrl, 4), true);

        var cg = new GeometryGroup();
        for (int i = 0; i < 4; i++) {
            cg.Children.Add(new LineGeometry(creases[i, 0], creases[i, 1]));
        }
        creaseGeom = cg;
    }

    void UpdateSingleArmVisuals(ArmLimbVisuals vis, DeskModuleConfig cfg, Point shoulder, Point wrist, double outwardSign, bool isMouse) {
        Point elbow = SolveArmElbow(shoulder, wrist, 49.0, 47.0, outwardSign);
        Point uMid = new Point((shoulder.X + elbow.X) * 0.5 + outwardSign * 3.0, (shoulder.Y + elbow.Y) * 0.5 + 3.0);
        Point fMid = new Point((elbow.X + wrist.X) * 0.5 + outwardSign * 2.0, (elbow.Y + wrist.Y) * 0.5 + 4.0);

        // 1. 桌面接触软阴影
        var shPts = new List<Point>(12);
        for (int i = 0; i <= 11; i++) {
            Point pS; Vector tS, nS;
            EvalQuadBezier(elbow, fMid, wrist, i / 11.0, out pS, out tS, out nS);
            shPts.Add(new Point(pS.X, pS.Y + 5.0));
        }
        vis.ShadowBand.Data = BuildPolygonGeometry(shPts, false);
        vis.ShadowPalm.Data = new EllipseGeometry(new Point(wrist.X, wrist.Y + 9.0), 14.0, 9.0);

        bool detached = cfg.armStyle == "detached_glove";
        Geometry gMain, gShade, gHi, gStroke;

        if (detached) {
            // 上臂白皙裸肩段 (0 -> 0.34)
            BuildTaperedLimbGeoms(shoulder, uMid, elbow, 0.0, 0.34, 12,
                delegate(double u) { return 9.5 + 0.3 * Math.Sin(Math.PI * u); },
                true, 0.0, false, 1.8, false, out gMain, out gShade, out gHi, out gStroke);
            vis.UpperSkinFill.Data = gMain;
            vis.UpperSkinShade.Data = gShade;
            vis.UpperSkinStroke.Data = gStroke;

            // 微鼓分离粉袖套段 (0.28 -> 1.0) + 柳叶弧形袖脊高光
            BuildTaperedLimbGeoms(shoulder, uMid, elbow, 0.28, 1.0, 20,
                delegate(double u) { return 9.9 + 1.45 * Math.Sin(Math.PI * Math.Pow(u, 0.85)); },
                false, 2.0, true, 0.0, true, out gMain, out gShade, out gHi, out gStroke);
            vis.SleeveFill.Data = gMain;
            vis.SleeveShade.Data = gShade;
            vis.SleeveHi.Data = gHi;
            vis.SleeveStroke.Data = gStroke;
        } else {
            vis.UpperSkinFill.Data = Geometry.Empty;
            vis.UpperSkinShade.Data = Geometry.Empty;
            vis.UpperSkinStroke.Data = Geometry.Empty;

            BuildTaperedLimbGeoms(shoulder, uMid, elbow, 0.0, 1.0, 20,
                delegate(double u) { return 9.4 + 1.35 * Math.Sin(Math.PI * u); },
                true, 0.0, true, 0.0, true, out gMain, out gShade, out gHi, out gStroke);
            vis.SleeveFill.Data = gMain;
            vis.SleeveShade.Data = gShade;
            vis.SleeveHi.Data = gHi;
            vis.SleeveStroke.Data = gStroke;
        }

        // 连体无缝长白手套/前臂 + 3/4 俯视五指小手
        Geometry glvOut, glvSh, glvCr;
        BuildSeamlessGloveAndHandGeoms(elbow, fMid, wrist, 1.58, isMouse, out glvOut, out glvSh, out glvCr);
        vis.ForeGloveFill.Data = glvOut;
        vis.ForeGloveShade.Data = glvSh;
        vis.ForeGloveStroke.Data = glvOut;
        vis.ForeCreases.Data = glvCr;

        // 圆角流线型 V 字护腕精准骑乘在肘关节交界处
        Point uEnd, fStart;
        Vector uTan, uNorm, fTan, fNorm;
        EvalQuadBezier(shoulder, uMid, elbow, 1.0, out uEnd, out uTan, out uNorm);
        EvalQuadBezier(elbow, fMid, wrist, 0.0, out fStart, out fTan, out fNorm);
        Vector bTan = new Vector(0.65 * fTan.X + 0.35 * uTan.X, 0.65 * fTan.Y + 0.35 * uTan.Y);
        double bLen = Math.Max(1e-6, bTan.Length);
        bTan = new Vector(bTan.X / bLen, bTan.Y / bLen);
        Vector bNorm = new Vector(-bTan.Y, bTan.X);

        Geometry cMid, cHi, cDark;
        BuildCurvedVCuffGeoms(fStart, bTan, bNorm, 10.2, out cMid, out cHi, out cDark);
        vis.CuffMid.Data = cMid;
        vis.CuffHi.Data = cHi;
        vis.CuffDark.Data = cDark;
        vis.CuffStroke.Data = cMid;
    }

    void UpdateSimulatedHands(double breathOffset) {
        if (leftArmVis == null || rightArmVis == null || deskHomography == null || actors.Count != 1) return;
        var host = actors[0];
        var cfg = GetDeskConfig(host);

        Point shL = new Point(cfg.shoulderLeftX * DeskBaseSize, cfg.shoulderY * DeskBaseSize);
        Point shR = new Point(cfg.shoulderRightX * DeskBaseSize, cfg.shoulderY * DeskBaseSize);

        // 左臂（角色右臂 -> 握持并滑动点击鼠标）
        double mLocalX = 153.0 + mouseOffsetX * 2.2;
        double mLocalY = 88.0 + mouseOffsetY * 2.0 + mousePressDepth * 3.0;
        // 指尖落在远离角色一侧的按键区，手腕沿肩到指尖方向后退一个手长，使手掌完整覆盖鼠标
        Point tipL = ProjectPt(deskHomography, mLocalX, mLocalY + 17.0);
        Vector dirL = tipL - shL;
        double dirLen = Math.Max(1.0, dirL.Length);
        Point wristL = new Point(tipL.X - dirL.X / dirLen * 27.0, tipL.Y - dirL.Y / dirLen * 27.0 + breathOffset * 0.45);
        UpdateSingleArmVisuals(leftArmVis, cfg, shL, wristL, -1.0, true);

        // 右臂（角色左臂 -> 实时飞向并敲击 18 键键盘）
        Point keyPt = ProjectPt(deskHomography, kbCurLocal.X, kbCurLocal.Y);
        double tapOffset = kbPressDepth > 0.05 ? (-2.6 + kbPressDepth * 5.8) : (breathOffset * 0.55);
        Point wristR = new Point(keyPt.X + 6.0, keyPt.Y - 15.0 + tapOffset);
        UpdateSingleArmVisuals(rightArmVis, cfg, shR, wristR, 1.0, false);
    }

    void LayoutInputSyncPad() {
        if (inputPad == null || armOverlay == null || capeUnderlay == null || collarOverlay == null) return;
        bool active = inputSync && !preview && audition == null && actors.Count == 1;
        capeUnderlay.Visibility = active ? Visibility.Visible : Visibility.Collapsed;
        inputPad.Visibility = active ? Visibility.Visible : Visibility.Collapsed;
        armOverlay.Visibility = active ? Visibility.Visible : Visibility.Collapsed;
        collarOverlay.Visibility = (active && collarOverlay.Source != null) ? Visibility.Visible : Visibility.Collapsed;

        foreach (var a in actors) {
            if (!active) a.Portrait.Clip = null;
        }
        if (!active) return;

        var host = actors[0];
        if (host.Person != null && host.Person.id != padActorId) RebuildInputSyncPadVisuals();
        if (currentDeskQuad == null || currentDeskQuad.Length < 2) return;

        double pw = Math.Max(32.0, host.Portrait.Width);
        double ph = Math.Max(32.0, host.Portrait.Height);
        double pLeft = host.Anchor.X - pw * 0.5;
        double pTop = host.Anchor.Y - ph * 0.5;
        double sx = pw / DeskBaseSize;
        double sy = ph / DeskBaseSize;

        var scaleTf = new ScaleTransform(sx, sy);
        Canvas.SetLeft(capeUnderlay, pLeft);
        Canvas.SetTop(capeUnderlay, pTop);
        capeUnderlay.RenderTransform = scaleTf;

        Canvas.SetLeft(inputPad, pLeft);
        Canvas.SetTop(inputPad, pTop);
        inputPad.RenderTransform = scaleTf;

        Canvas.SetLeft(armOverlay, pLeft);
        Canvas.SetTop(armOverlay, pTop);
        armOverlay.RenderTransform = scaleTf;

        collarOverlay.Width = pw;
        collarOverlay.Height = ph;
        Canvas.SetLeft(collarOverlay, pLeft);
        Canvas.SetTop(collarOverlay, pTop);

        // 沿 2.5D 桌沿后缘做严丝合缝的斜边裁切（同步作用于斗篷背衬、Live2D 角色与纯净翻领前景层）
        Point backL = currentDeskQuad[0];
        Point backR = currentDeskQuad[1];
        double slope = (backR.Y - backL.Y) / Math.Max(1.0, backR.X - backL.X);
        double yLeftBase = backL.Y + slope * (0.0 - backL.X) + 1.8;
        double yRightBase = backL.Y + slope * (DeskBaseSize - backL.X) + 1.8;

        var baseClipFig = new PathFigure { StartPoint = new Point(0, 0), IsClosed = true };
        baseClipFig.Segments.Add(new LineSegment(new Point(DeskBaseSize, 0), true));
        baseClipFig.Segments.Add(new LineSegment(new Point(DeskBaseSize, yRightBase), true));
        baseClipFig.Segments.Add(new LineSegment(new Point(0, yLeftBase), true));
        capeUnderlay.Clip = new PathGeometry(new[] { baseClipFig });

        var portraitClipFig = new PathFigure { StartPoint = new Point(0, 0), IsClosed = true };
        portraitClipFig.Segments.Add(new LineSegment(new Point(pw, 0), true));
        portraitClipFig.Segments.Add(new LineSegment(new Point(pw, yRightBase * sy), true));
        portraitClipFig.Segments.Add(new LineSegment(new Point(0, yLeftBase * sy), true));
        var portraitClip = new PathGeometry(new[] { portraitClipFig });
        host.Portrait.Clip = portraitClip;
        collarOverlay.Clip = portraitClip;
    }

    // 开启键鼠同步模式：仅允许单人模式，组队模式下点击拦截并给出明确提示
    void SetInputSync(bool enabled) {
        if (enabled && (actors.Count > 1 || (party != null && party.IndexOf('+') >= 0))) {
            inputSync = false;
            SyncPreferences();
            NotifyInputSyncSingleOnly("键鼠同步仅支持单人模式，请先切换为单个角色。");
            return;
        }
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
        if (actors.Count == 1 && !changingCast) ResizeCast(zoom);
        LayoutInputSyncPad();
        UpdateSimulatedHands(0.0);
        SyncPreferences();
    }

    void PollInputSync(double dt) {
        if (!inputSync || preview || audition != null || actors.Count != 1) {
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

        Color accent = ParseColor(theme != null ? theme.accent : "#EE6091", Color.FromRgb(238, 96, 145));
        Brush activeBg = new SolidColorBrush(Color.FromRgb(238, 96, 145));
        if (theme != null && !String.IsNullOrEmpty(theme.accent) && productName != "魔伊") {
            activeBg = new SolidColorBrush(accent);
        }
        Brush normalBg = Brushes.White;
        Brush activeFg = Brushes.White;
        Brush normalFg = new SolidColorBrush(Color.FromRgb(88, 58, 76));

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
                DeskKeyVisual kVis;
                if (deskKeys.TryGetValue(kv.Value, out kVis) && (edge || !anyKeyEdge))
                    latestKeyCenter = kVis.LocalCenter;
            }
            if (edge) {
                anyKeyEdge = true;
                DeskKeyVisual kVis;
                if (deskKeys.TryGetValue(kv.Value, out kVis))
                    latestKeyCenter = kVis.LocalCenter;
            }
        }

        foreach (var kv in deskKeys) {
            bool on = activeDeskKeys.Contains(kv.Key);
            DeskKeyVisual vis = kv.Value;
            vis.CapPath.Fill = on ? activeBg : normalBg;
            vis.CapPath.Data = on ? vis.PressedGeom : vis.NormalGeom;
            vis.LabelText.Foreground = on ? activeFg : normalFg;
            if (vis.LabelGroup != null && vis.LabelGroup.Children.Count >= 2) {
                vis.LabelGroup.Children[1] = on ? vis.PressedMatrix : vis.NormalMatrix;
            }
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

        bool mLeft = (GetAsyncKeyState(0x01) & 0x8000) != 0;
        bool mRight = (GetAsyncKeyState(0x02) & 0x8000) != 0;
        bool mLeftEdge = mLeft && !prevKeyDown[0x01];
        bool mRightEdge = mRight && !prevKeyDown[0x02];
        prevKeyDown[0x01] = mLeft;
        prevKeyDown[0x02] = mRight;
        if (mLeft || mRight) mousePressDepth = Math.Min(1.0, mousePressDepth + safeDt * 22.0);
        else mousePressDepth = Math.Max(0.0, mousePressDepth - safeDt * 12.0);

        NativePoint cur;
        if (GetCursorPos(out cur)) {
            if (hasLastCursor) {
                double dx = cur.X - lastCursorPos.X;
                double dy = cur.Y - lastCursorPos.Y;
                mouseOffsetX = Math.Max(-8.5, Math.Min(8.5, mouseOffsetX * 0.90 - dx * 0.07));
                mouseOffsetY = Math.Max(-6.5, Math.Min(6.5, mouseOffsetY * 0.90 + dy * 0.06));
            }
            lastCursorPos = cur;
            hasLastCursor = true;
        }
        UpdateMouseGeometry(mLeft, mRight);

        if (anyKeyEdge) {
            syncHeadBounce = 0.65;
            syncHeadTilt = (latestKeyCenter.X - 395.0) * 0.0028;
        }
        if (!pressed && !ContextMenu.IsOpen && (mLeftEdge || mRightEdge)) {
            syncHeadBounce = Math.Max(syncHeadBounce, 0.48);
            syncHeadTilt = -0.26;
        }

        UpdateSimulatedHands(Math.Sin(syncAnimPhase * 2.4) * 1.1);
    }

    int CaptureDeskShot(Application app, string outputPath) {
        testingSettings = true;
        ShowActivated = false;
        Topmost = false;
        if (actors.Count > 1) SetParty("illya");
        SetZoom(2.0, false);
        SetInputSync(true);
        var timer = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromMilliseconds(120) };
        int ticks = 0;
        timer.Tick += delegate {
            ticks++;
            var actor = actors.Count > 0 ? actors[0] : null;
            if (actor != null && actor.Model != null && actor.Model.Bitmap == null && ticks < 40) return;
            if (ticks < 10) return;
            timer.Stop();
            try {
                // 截图时点亮 W 键展示 v13 标准敲键姿态
                DeskKeyVisual wVis;
                if (deskKeys.TryGetValue("W", out wVis)) {
                    wVis.CapPath.Fill = new SolidColorBrush(Color.FromRgb(238, 96, 145));
                    wVis.CapPath.Data = wVis.PressedGeom;
                    wVis.LabelText.Foreground = Brushes.White;
                    if (wVis.LabelGroup != null && wVis.LabelGroup.Children.Count >= 2)
                        wVis.LabelGroup.Children[1] = wVis.PressedMatrix;
                    kbCurLocal = kbTargetLocal = wVis.LocalCenter;
                    kbPressDepth = 0.65;
                }
                mousePressDepth = 0.0;
                UpdateMouseGeometry(false, false);
                LayoutInputSyncPad();
                UpdateSimulatedHands(0.0);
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
        if (!inputSync || preview || testingSettings || pressed || ContextMenu.IsOpen) return false;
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
