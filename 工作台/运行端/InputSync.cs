using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;

// 皮套人直播级键鼠同步融合模组：
// 开启时自动置顶、隐藏原站姿双臂、按桌沿裁切下半身，让角色如主播般坐在桌前，用原画配色柔美仿真双手操作正对角色的平面键鼠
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

    bool inputSync;
    bool hasTopmostBackup;
    bool topmostBeforeSync;
    double syncLeftArm;
    double syncRightArm;
    double syncHeadBounce;
    double syncHeadTilt;
    readonly bool[] prevKeyDown = new bool[256];

    // 融合直播桌台与键鼠
    Canvas inputPad;
    string padActorId = "";
    readonly Dictionary<int, Border> keyCapBorders = new Dictionary<int, Border>();
    readonly Dictionary<int, TextBlock> keyCapTexts = new Dictionary<int, TextBlock>();
    readonly Dictionary<int, Point> keyCapCenters = new Dictionary<int, Point>();
    Border mouseLeftBtn, mouseRightBtn, mouseBody;
    TranslateTransform mouseSlide;
    double mouseOffsetX, mouseOffsetY;
    NativePoint lastCursorPos;
    bool hasLastCursor;

    // 融合仿真双手（画面左侧=角色右手握鼠，画面右侧=角色左手敲键盘）
    Canvas mouseHandVisual, kbHandVisual;
    TranslateTransform mouseHandPos, kbHandPos;
    RotateTransform kbHandRot;
    Point kbRestPoint = new Point(142, 44);
    Point kbTargetPoint = new Point(142, 44);
    Point kbCurPoint = new Point(142, 44);
    double kbPressDepth;
    double mousePressDepth;
    double syncAnimPhase;

    sealed class KeyDef {
        public int Vk;
        public string Label;
        public double WidthUnits;
        public KeyDef(int vk, string label, double w) {
            Vk = vk; Label = label; WidthUnits = w;
        }
    }

    // 正对角色方向的键盘布局：顶部近身侧为 Space 排，底部远离角色侧为数字 1~0 排，按角色面向视角镜像排布
    static readonly KeyDef[][] PadRowsFacingRole = {
        new[] {
            new KeyDef(0xBE,".",1.5), new KeyDef(0xBC,",",1.4),
            new KeyDef(0x20,"Space",5.5),
            new KeyDef(0x12,"Alt",1.4), new KeyDef(0xA2,"Ctrl",1.6),
        },
        new[] {
            new KeyDef(0x27,"→",1.1), new KeyDef(0x28,"↓",1.0), new KeyDef(0x25,"←",1.0),
            new KeyDef(0x4D,"M",1.0), new KeyDef(0x4E,"N",1.0), new KeyDef(0x42,"B",1.0),
            new KeyDef(0x56,"V",1.0), new KeyDef(0x43,"C",1.0), new KeyDef(0x58,"X",1.0),
            new KeyDef(0x5A,"Z",1.0), new KeyDef(0xA0,"⇧",1.3),
        },
        new[] {
            new KeyDef(0x26,"↑",1.4), new KeyDef(0xBA,";",1.0), new KeyDef(0x4C,"L",1.0),
            new KeyDef(0x4B,"K",1.0), new KeyDef(0x4A,"J",1.0), new KeyDef(0x48,"H",1.0),
            new KeyDef(0x47,"G",1.0), new KeyDef(0x46,"F",1.0), new KeyDef(0x44,"D",1.0),
            new KeyDef(0x53,"S",1.0), new KeyDef(0x41,"A",1.0),
        },
        new[] {
            new KeyDef(0x0D,"↵",1.4), new KeyDef(0x50,"P",1.0), new KeyDef(0x4F,"O",1.0),
            new KeyDef(0x49,"I",1.0), new KeyDef(0x55,"U",1.0), new KeyDef(0x59,"Y",1.0),
            new KeyDef(0x54,"T",1.0), new KeyDef(0x52,"R",1.0), new KeyDef(0x45,"E",1.0),
            new KeyDef(0x57,"W",1.0), new KeyDef(0x51,"Q",1.0),
        },
        new[] {
            new KeyDef(0x08,"←",1.4), new KeyDef(0x30,"0",1.0), new KeyDef(0x39,"9",1.0),
            new KeyDef(0x38,"8",1.0), new KeyDef(0x37,"7",1.0), new KeyDef(0x36,"6",1.0),
            new KeyDef(0x35,"5",1.0), new KeyDef(0x34,"4",1.0), new KeyDef(0x33,"3",1.0),
            new KeyDef(0x32,"2",1.0), new KeyDef(0x31,"1",1.0),
        },
    };

    void InitInputSyncPad() {
        if (inputPad != null) return;
        inputPad = new Canvas {
            Width = 210,
            Height = 82,
            IsHitTestVisible = false,
            ClipToBounds = false,
            Visibility = inputSync ? Visibility.Visible : Visibility.Collapsed,
        };
        Panel.SetZIndex(inputPad, 5);
        stage.Children.Add(inputPad);
        RebuildInputSyncPadVisuals();
    }

    // 从角色原画自动采样衣袖主色与肤色，保证仿真手臂与角色立绘自然融合
    static Color SampleBitmapRegionColor(BitmapSource bmp, double x0, double y0, double x1, double y1, Color fallback) {
        if (bmp == null) return fallback;
        try {
            int w = bmp.PixelWidth, h = bmp.PixelHeight;
            int sx = Math.Max(0, Math.Min(w - 1, (int)(w * x0)));
            int sy = Math.Max(0, Math.Min(h - 1, (int)(h * y0)));
            int rw = Math.Max(1, Math.Min(w - sx, (int)(w * (x1 - x0))));
            int rh = Math.Max(1, Math.Min(h - sy, (int)(h * (y1 - y0))));
            var cropped = new CroppedBitmap(bmp, new Int32Rect(sx, sy, rw, rh));
            var fmt = new FormatConvertedBitmap(cropped, PixelFormats.Bgra32, null, 0);
            byte[] pix = new byte[rw * rh * 4];
            fmt.CopyPixels(pix, rw * 4, 0);
            long sr = 0, sg = 0, sb = 0, cnt = 0;
            for (int i = 0; i < pix.Length; i += 4) {
                if (pix[i + 3] < 210) continue;
                int lum = (pix[i + 2] * 3 + pix[i + 1] * 6 + pix[i]) / 10;
                if (lum < 45) continue; // 跳过细线稿深色像素
                sb += pix[i]; sg += pix[i + 1]; sr += pix[i + 2]; cnt++;
            }
            if (cnt > 12) return Color.FromRgb((byte)(sr / cnt), (byte)(sg / cnt), (byte)(sb / cnt));
        } catch (Exception) { }
        return fallback;
    }

    // 构建正对角色方向的扁平直播桌面、左侧鼠标（角色右手）、右侧键盘（角色左手）以及与原画融合的柔美仿真双手
    void RebuildInputSyncPadVisuals() {
        if (inputPad == null) return;
        inputPad.Children.Clear();
        keyCapBorders.Clear();
        keyCapTexts.Clear();
        keyCapCenters.Clear();

        Actor host = actors.Count > 0 ? actors[0] : null;
        padActorId = host != null && host.Person != null ? host.Person.id : "";

        Color bg = ParseColor(theme != null ? theme.bubbleBg : "#FFF8FB", Color.FromRgb(255, 248, 251));
        Color bd = ParseColor(theme != null ? theme.bubbleBorder : "#DEABC2", Color.FromRgb(222, 171, 194));
        Color accent = ParseColor(theme != null ? theme.accent : "#C83A77", Color.FromRgb(200, 58, 119));
        Color txt = ParseColor(theme != null ? theme.text : "#5E354E", Color.FromRgb(94, 53, 78));

        // 采样角色真实衣服主色用于袖口，肤色采用柔和通透的二次元白皙肤色（避免误采刘海阴影）
        Color sleeveCol = host != null ? SampleBitmapRegionColor(host.Still, 0.42, 0.46, 0.58, 0.56, bg) : bg;
        Color skinCol = Color.FromRgb(255, 236, 226);

        Brush deskBrush = new SolidColorBrush(Color.FromArgb(248, bg.R, bg.G, bg.B));
        Brush padBdBrush = new SolidColorBrush(bd);
        Brush keyBgBrush = new SolidColorBrush(Color.FromArgb(250, 255, 255, 255));
        Brush txtBrush = new SolidColorBrush(txt);

        // 0. 扁平直播桌台（带轻微底边厚度，像主播面前的真实桌面）
        var deskLip = new Border {
            Width = 210, Height = 75, CornerRadius = new CornerRadius(12),
            Background = new SolidColorBrush(bd),
            Effect = new DropShadowEffect { BlurRadius = 10, ShadowDepth = 2, Opacity = 0.22, Color = Color.FromRgb(55, 38, 65) },
        };
        Canvas.SetLeft(deskLip, 0); Canvas.SetTop(deskLip, 7);
        inputPad.Children.Add(deskLip);

        var desk = new Border {
            Width = 210, Height = 72, CornerRadius = new CornerRadius(12),
            Background = deskBrush, BorderBrush = padBdBrush, BorderThickness = new Thickness(1.3),
        };
        Canvas.SetLeft(desk, 0); Canvas.SetTop(desk, 5);
        inputPad.Children.Add(desk);

        // 1. 画面左侧（角色右手侧）：鼠标垫 + 正对角色方向的鼠标（掌托朝上近角色，左右键朝下向桌外）
        var mousePad = new Border {
            Width = 46, Height = 62, CornerRadius = new CornerRadius(9),
            Background = new SolidColorBrush(Color.FromArgb(115, bd.R, bd.G, bd.B)),
            BorderBrush = padBdBrush, BorderThickness = new Thickness(0.9), ClipToBounds = true,
        };
        var mouseCanvas = new Canvas { Width = 44, Height = 60 };
        mouseSlide = new TranslateTransform(0, 0);

        var mouseGrid = new Grid { Width = 26, Height = 38 };
        mouseGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(21) }); // 掌托近角色
        mouseGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(17) }); // 左右键朝外
        mouseGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        mouseGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        var palm = new Border { CornerRadius = new CornerRadius(11, 11, 0, 0), Background = keyBgBrush };
        Grid.SetRow(palm, 0); Grid.SetColumnSpan(palm, 2);

        mouseRightBtn = new Border {
            CornerRadius = new CornerRadius(0, 0, 0, 9), Background = keyBgBrush,
            BorderBrush = padBdBrush, BorderThickness = new Thickness(0, 0.8, 0.6, 0),
        };
        Grid.SetRow(mouseRightBtn, 1); Grid.SetColumn(mouseRightBtn, 0);

        mouseLeftBtn = new Border {
            CornerRadius = new CornerRadius(0, 0, 9, 0), Background = keyBgBrush,
            BorderBrush = padBdBrush, BorderThickness = new Thickness(0.6, 0.8, 0, 0),
        };
        Grid.SetRow(mouseLeftBtn, 1); Grid.SetColumn(mouseLeftBtn, 1);

        var wheel = new Border {
            Width = 2.8, Height = 6.5, CornerRadius = new CornerRadius(1.4),
            Background = padBdBrush, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center,
        };
        Grid.SetRow(wheel, 1); Grid.SetColumnSpan(wheel, 2);

        mouseGrid.Children.Add(palm);
        mouseGrid.Children.Add(mouseRightBtn);
        mouseGrid.Children.Add(mouseLeftBtn);
        mouseGrid.Children.Add(wheel);

        mouseBody = new Border {
            Width = 28, Height = 40, CornerRadius = new CornerRadius(11),
            BorderBrush = padBdBrush, BorderThickness = new Thickness(1.1),
            Background = keyBgBrush, Child = mouseGrid, RenderTransform = mouseSlide,
        };
        Canvas.SetLeft(mouseBody, 8); Canvas.SetTop(mouseBody, 10);
        mouseCanvas.Children.Add(mouseBody);
        mousePad.Child = mouseCanvas;
        Canvas.SetLeft(mousePad, 6); Canvas.SetTop(mousePad, 10);
        inputPad.Children.Add(mousePad);

        // 2. 画面右侧（角色左手侧）：正对角色方向的扁平迷你键盘
        const double kbLeft = 56;
        const double kbTop = 10;
        var kbBorder = new Border {
            Width = 148, Height = 62, CornerRadius = new CornerRadius(9),
            Background = new SolidColorBrush(Color.FromArgb(100, bd.R, bd.G, bd.B)),
            BorderBrush = padBdBrush, BorderThickness = new Thickness(0.9),
        };
        Canvas.SetLeft(kbBorder, kbLeft); Canvas.SetTop(kbBorder, kbTop);
        inputPad.Children.Add(kbBorder);

        const double unitW = 10.6;
        const double gap = 1.4;
        const double keyH = 9.8;
        double curY = kbTop + 3.5;
        foreach (var row in PadRowsFacingRole) {
            double curX = kbLeft + 4;
            foreach (var k in row) {
                double kw = k.WidthUnits * unitW + (k.WidthUnits > 1.2 ? (k.WidthUnits - 1) * gap : 0);
                var tb = new TextBlock {
                    Text = k.Label,
                    FontSize = k.Label.Length > 1 ? 6.0 : 6.9,
                    FontWeight = FontWeights.SemiBold,
                    Foreground = txtBrush,
                    HorizontalAlignment = HorizontalAlignment.Center,
                    VerticalAlignment = VerticalAlignment.Center,
                };
                var cap = new Border {
                    Width = kw, Height = keyH, CornerRadius = new CornerRadius(2.6),
                    Background = keyBgBrush, BorderBrush = padBdBrush, BorderThickness = new Thickness(0.75),
                    Child = tb, RenderTransform = new TranslateTransform(0, 0),
                };
                Canvas.SetLeft(cap, curX); Canvas.SetTop(cap, curY);
                inputPad.Children.Add(cap);
                keyCapBorders[k.Vk] = cap;
                keyCapTexts[k.Vk] = tb;
                keyCapCenters[k.Vk] = new Point(curX + kw * 0.5, curY + keyH * 0.5);
                curX += kw + gap;
            }
            curY += keyH + 1.5;
        }
        Point wasd;
        if (keyCapCenters.TryGetValue(0x57, out wasd)) kbRestPoint = kbTargetPoint = kbCurPoint = wasd;

        // 3. 精致圆润 Q 版萌手（Bongo Cat / CatTuber 融合风格，带柔和落地投影，无割裂假胳膊）
        Brush lineBrush = new SolidColorBrush(Color.FromRgb(118, 82, 96));
        Brush skinBrush = new SolidColorBrush(skinCol);
        Brush cuffBrush = new SolidColorBrush(accent);
        Brush sleeveBrush = new SolidColorBrush(sleeveCol);

        mouseHandPos = new TranslateTransform(29, 32);
        mouseHandVisual = BuildCuteHandVisual(skinBrush, sleeveBrush, lineBrush, cuffBrush, true);
        mouseHandVisual.RenderTransform = mouseHandPos;
        inputPad.Children.Add(mouseHandVisual);

        kbHandPos = new TranslateTransform(kbCurPoint.X, kbCurPoint.Y);
        kbHandRot = new RotateTransform(0);
        var kbGroup = new TransformGroup();
        kbGroup.Children.Add(kbHandRot);
        kbGroup.Children.Add(kbHandPos);
        kbHandVisual = BuildCuteHandVisual(skinBrush, sleeveBrush, lineBrush, cuffBrush, false);
        kbHandVisual.RenderTransform = kbGroup;
        inputPad.Children.Add(kbHandVisual);

        UpdateSimulatedHands(0);
        LayoutInputSyncPad();
    }

    static Canvas BuildCuteHandVisual(Brush skin, Brush sleeve, Brush outline, Brush cuffAccent, bool isMouseHand) {
        var hand = new Canvas {
            Width = 22, Height = 22,
            Effect = new DropShadowEffect { BlurRadius = 4, ShadowDepth = 1.5, Opacity = 0.22, Color = Color.FromRgb(55, 35, 60) },
        };
        // 圆润小袖边（紧贴手腕上方，与角色衣服主色呼应）
        var wrist = new Border {
            Width = 14, Height = 7, CornerRadius = new CornerRadius(5, 5, 2, 2),
            Background = sleeve, BorderBrush = outline, BorderThickness = new Thickness(1.1),
        };
        Canvas.SetLeft(wrist, -7); Canvas.SetTop(wrist, -12.5);
        hand.Children.Add(wrist);

        var cuff = new Border {
            Width = 14, Height = 3.2, CornerRadius = new CornerRadius(1.6),
            Background = cuffAccent, BorderBrush = outline, BorderThickness = new Thickness(0.9),
        };
        Canvas.SetLeft(cuff, -7); Canvas.SetTop(cuff, -8.2);
        hand.Children.Add(cuff);

        // 圆润 Q 版小手掌
        var palm = new Ellipse {
            Width = isMouseHand ? 17 : 15.5,
            Height = isMouseHand ? 14.5 : 13.5,
            Fill = skin, Stroke = outline, StrokeThickness = 1.2,
        };
        Canvas.SetLeft(palm, isMouseHand ? -8.5 : -7.75);
        Canvas.SetTop(palm, -6.5);
        hand.Children.Add(palm);

        // 柔和可爱双指垫
        var f1 = new Ellipse { Width = 4.6, Height = 5.6, Fill = skin, Stroke = outline, StrokeThickness = 0.95 };
        var f2 = new Ellipse { Width = 4.6, Height = 5.6, Fill = skin, Stroke = outline, StrokeThickness = 0.95 };
        Canvas.SetLeft(f1, -4.8); Canvas.SetTop(f1, 2.5);
        Canvas.SetLeft(f2, 0.4); Canvas.SetTop(f2, 2.5);
        hand.Children.Add(f1);
        hand.Children.Add(f2);
        return hand;
    }

    void UpdateSimulatedHands(double breathOffset) {
        if (mouseHandVisual == null || kbHandVisual == null) return;
        // 1. 画面左侧（角色右手）：紧握平面小鼠标，随鼠标移动与点击实时下压
        double mx = 6 + 8 + 14 + mouseOffsetX;
        double my = 10 + 10 + 17 + mouseOffsetY + mousePressDepth * 2.2 + breathOffset * 0.35;
        mouseHandPos.X = mx;
        mouseHandPos.Y = my;

        // 2. 画面右侧（角色左手）：精准滑向正在按下的键帽上方轻拍下压
        double kx = kbCurPoint.X;
        double ky = kbCurPoint.Y - 3.5 + kbPressDepth * 4.0 + (1 - kbPressDepth) * breathOffset;
        kbHandPos.X = kx;
        kbHandPos.Y = ky;
        kbHandRot.Angle = Math.Max(-14, Math.Min(14, (kx - 140) * 0.18));
    }

    // 随桌宠缩放将直播桌架在角色胸下/腰部（54% 处），完美露出头部、领口与上半身并裁切桌底下半身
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

        double scale = Math.Max(0.68, Math.Min(1.65, host.Portrait.Width / 206.0));
        inputPad.RenderTransformOrigin = new Point(0.5, 0.0);
        inputPad.RenderTransform = new ScaleTransform(scale, scale);

        double portraitTop = host.Anchor.Y - host.Portrait.Height * 0.5;
        double deskY = portraitTop + host.Portrait.Height * 0.54;
        double left = host.Anchor.X - inputPad.Width * 0.5;
        Canvas.SetLeft(inputPad, Math.Max(2, Math.Min(Width - inputPad.Width - 2, left)));
        Canvas.SetTop(inputPad, Math.Max(4, Math.Min(Height - inputPad.Height * scale - 2, deskY)));

        double clipH = Math.Max(10, (deskY + 12 * scale) - portraitTop);
        host.Portrait.Clip = new RectangleGeometry(new Rect(0, 0, host.Portrait.Width, clipH));
    }

    // 开启键鼠同步模式：自动置顶，关闭散步、特殊动作与语音，专心进入直播键鼠融合状态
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
        syncLeftArm *= decay;
        syncRightArm *= decay;
        syncHeadBounce *= decay;
        syncHeadTilt *= decay;

        Color accent = ParseColor(theme != null ? theme.accent : "#C83A77", Color.FromRgb(200, 58, 119));
        Color txt = ParseColor(theme != null ? theme.text : "#5E354E", Color.FromRgb(94, 53, 78));
        Brush activeBg = new SolidColorBrush(accent);
        Brush normalBg = new SolidColorBrush(Color.FromArgb(250, 255, 255, 255));
        Brush activeFg = Brushes.White;
        Brush normalFg = new SolidColorBrush(txt);

        bool anyKeyDown = false;
        bool anyKeyEdge = false;
        Point latestKeyCenter = kbTargetPoint;

        foreach (var kv in keyCapBorders) {
            int vk = kv.Key;
            bool down = (GetAsyncKeyState(vk) & 0x8000) != 0;
            bool edge = down && !prevKeyDown[vk];
            prevKeyDown[vk] = down;

            var cap = kv.Value;
            var tb = keyCapTexts[vk];
            var tr = (TranslateTransform)cap.RenderTransform;
            if (down) {
                cap.Background = activeBg;
                tb.Foreground = activeFg;
                tr.Y = 1.3;
                anyKeyDown = true;
                if (edge || !anyKeyEdge) latestKeyCenter = keyCapCenters[vk];
            } else {
                cap.Background = normalBg;
                tb.Foreground = normalFg;
                tr.Y = 0;
            }
            if (edge) {
                anyKeyEdge = true;
                latestKeyCenter = keyCapCenters[vk];
            }
        }

        if (anyKeyDown) {
            kbTargetPoint = latestKeyCenter;
            kbPressDepth = Math.Min(1.0, kbPressDepth + safeDt * 18.0);
        } else {
            kbPressDepth = Math.Max(0.0, kbPressDepth - safeDt * 10.0);
            kbTargetPoint = new Point(
                kbTargetPoint.X + (kbRestPoint.X - kbTargetPoint.X) * Math.Min(1.0, safeDt * 3.5),
                kbTargetPoint.Y + (kbRestPoint.Y - kbTargetPoint.Y) * Math.Min(1.0, safeDt * 3.5));
        }

        double handFollow = 1.0 - Math.Exp(-safeDt / 0.032);
        kbCurPoint = new Point(
            kbCurPoint.X + (kbTargetPoint.X - kbCurPoint.X) * handFollow,
            kbCurPoint.Y + (kbTargetPoint.Y - kbCurPoint.Y) * handFollow);

        bool mLeft = (GetAsyncKeyState(0x01) & 0x8000) != 0;
        bool mRight = (GetAsyncKeyState(0x02) & 0x8000) != 0;
        bool mLeftEdge = mLeft && !prevKeyDown[0x01];
        bool mRightEdge = mRight && !prevKeyDown[0x02];
        prevKeyDown[0x01] = mLeft;
        prevKeyDown[0x02] = mRight;
        if (mouseLeftBtn != null) mouseLeftBtn.Background = mLeft ? activeBg : normalBg;
        if (mouseRightBtn != null) mouseRightBtn.Background = mRight ? activeBg : normalBg;
        if (mLeft || mRight) mousePressDepth = Math.Min(1.0, mousePressDepth + safeDt * 20.0);
        else mousePressDepth = Math.Max(0.0, mousePressDepth - safeDt * 12.0);

        NativePoint pt;
        if (GetCursorPos(out pt)) {
            if (hasLastCursor) {
                double dx = pt.X - lastCursorPos.X;
                double dy = pt.Y - lastCursorPos.Y;
                mouseOffsetX = Math.Max(-6.5, Math.Min(6.5, mouseOffsetX * 0.90 - dx * 0.07));
                mouseOffsetY = Math.Max(-8.0, Math.Min(8.0, mouseOffsetY * 0.90 + dy * 0.07));
                if (mouseSlide != null) {
                    mouseSlide.X = mouseOffsetX;
                    mouseSlide.Y = mouseOffsetY;
                }
            }
            lastCursorPos = pt;
            hasLastCursor = true;
        }

        if (anyKeyEdge) {
            syncHeadBounce = 0.72;
            syncHeadTilt = (latestKeyCenter.X - 135) * 0.012;
        }
        if (!pressed && !ContextMenu.IsOpen && (mLeftEdge || mRightEdge)) {
            syncHeadBounce = Math.Max(syncHeadBounce, 0.55);
            syncHeadTilt = -0.35;
        }

        UpdateSimulatedHands(Math.Sin(syncAnimPhase * 2.6) * 1.2);
    }

    // 启动参数 --desk-shot <path> 渲染一帧键鼠融合模组高清截图供视觉验收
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

    // 在开启键鼠同步模式时，使用屏幕全局鼠标坐标计算柔和视线方向
    bool TryGetGlobalLook(Actor actor, out double x, out double y) {
        x = y = 0;
        if (!inputSync || preview || pressed || ContextMenu.IsOpen) return false;
        NativePoint pt;
        if (!GetCursorPos(out pt)) return false;
        var source = PresentationSource.FromVisual(this);
        if (source == null || source.CompositionTarget == null) return false;
        Point cursorDip = source.CompositionTarget.TransformFromDevice.Transform(new Point(pt.X, pt.Y));
        double centerX = Left + actor.Anchor.X;
        double centerY = Top + actor.Anchor.Y - actor.Portrait.Height * 0.14;
        double dx = cursorDip.X - centerX;
        double dy = cursorDip.Y - centerY;
        x = Math.Tanh(dx / 420.0);
        y = Math.Tanh(-dy / 320.0);
        return true;
    }
}
