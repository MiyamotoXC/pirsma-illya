using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Shapes;

// 皮套人直播级键鼠同步模式：正对角色方向的扁平桌面键鼠 + 实时仿真双手敲击对应键帽与握持鼠标移动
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
    double syncLeftArm;
    double syncRightArm;
    double syncHeadBounce;
    double syncHeadTilt;
    readonly bool[] prevKeyDown = new bool[256];

    // 直播平面桌面与键鼠控件
    Canvas inputPad;
    readonly Dictionary<int, Border> keyCapBorders = new Dictionary<int, Border>();
    readonly Dictionary<int, TextBlock> keyCapTexts = new Dictionary<int, TextBlock>();
    readonly Dictionary<int, Point> keyCapCenters = new Dictionary<int, Point>();
    Border mouseLeftBtn, mouseRightBtn, mouseBody;
    TranslateTransform mouseSlide;
    double mouseOffsetX, mouseOffsetY;
    NativePoint lastCursorPos;
    bool hasLastCursor;

    // 实时仿真双手（画面左侧=角色右手握鼠标，画面右侧=角色左手敲键盘）
    System.Windows.Shapes.Path mouseArmPath, kbArmPath;
    Canvas mouseHandVisual, kbHandVisual;
    TranslateTransform mouseHandPos, kbHandPos;
    RotateTransform kbHandRot;
    Point kbRestPoint = new Point(146, 36);
    Point kbTargetPoint = new Point(146, 36);
    Point kbCurPoint = new Point(146, 36);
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

    // 正对角色方向的键盘布局：顶部靠近角色胸前为 Space 排，底部远离角色为数字 1~0 排，左右按角色视角镜像排布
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
            Width = 216,
            Height = 84,
            IsHitTestVisible = false,
            ClipToBounds = false,
            Visibility = inputSync ? Visibility.Visible : Visibility.Collapsed,
        };
        Panel.SetZIndex(inputPad, 5);
        stage.Children.Add(inputPad);
        RebuildInputSyncPadVisuals();
    }

    // 构建正对角色方向的扁平直播桌面、左侧鼠标垫+鼠标（角色右手）、右侧键盘（角色左手）以及实时仿真 Q 版双手
    void RebuildInputSyncPadVisuals() {
        if (inputPad == null) return;
        inputPad.Children.Clear();
        keyCapBorders.Clear();
        keyCapTexts.Clear();
        keyCapCenters.Clear();

        Color bg = ParseColor(theme != null ? theme.bubbleBg : "#FFF8FB", Color.FromRgb(255, 248, 251));
        Color bd = ParseColor(theme != null ? theme.bubbleBorder : "#DEABC2", Color.FromRgb(222, 171, 194));
        Color accent = ParseColor(theme != null ? theme.accent : "#C83A77", Color.FromRgb(200, 58, 119));
        Color txt = ParseColor(theme != null ? theme.text : "#5E354E", Color.FromRgb(94, 53, 78));
        Brush deskBrush = new SolidColorBrush(Color.FromArgb(240, bg.R, bg.G, bg.B));
        Brush padBdBrush = new SolidColorBrush(bd);
        Brush keyBgBrush = new SolidColorBrush(Color.FromArgb(248, 255, 255, 255));
        Brush txtBrush = new SolidColorBrush(txt);

        // 0. 扁平直播桌面台板
        var desk = new Border {
            Width = 216,
            Height = 78,
            CornerRadius = new CornerRadius(12),
            Background = deskBrush,
            BorderBrush = padBdBrush,
            BorderThickness = new Thickness(1.4),
            Effect = new DropShadowEffect { BlurRadius = 10, ShadowDepth = 2, Opacity = 0.2, Color = Color.FromRgb(55, 38, 65) },
        };
        Canvas.SetLeft(desk, 0);
        Canvas.SetTop(desk, 6);
        inputPad.Children.Add(desk);

        // 1. 画面左侧（角色右手侧）：扁平鼠标垫 + 正对角色方向的鼠标（掌托朝上近角色，左右键朝下向桌外）
        var mousePad = new Border {
            Width = 48,
            Height = 68,
            CornerRadius = new CornerRadius(9),
            Background = new SolidColorBrush(Color.FromArgb(140, bd.R, bd.G, bd.B)),
            BorderBrush = padBdBrush,
            BorderThickness = new Thickness(1.0),
            ClipToBounds = true,
        };
        var mouseCanvas = new Canvas { Width = 46, Height = 66 };
        mouseSlide = new TranslateTransform(0, 0);

        var mouseGrid = new Grid { Width = 28, Height = 40 };
        mouseGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(22) }); // 上半掌托（靠近角色）
        mouseGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(18) }); // 下半左/右键（朝向桌外）
        mouseGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        mouseGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        var palm = new Border {
            CornerRadius = new CornerRadius(12, 12, 0, 0),
            Background = keyBgBrush,
        };
        Grid.SetRow(palm, 0);
        Grid.SetColumnSpan(palm, 2);

        // 从面向观众的角色视角：角色右手食指（左键）在鼠标靠内侧（画面右侧），中指（右键）在靠外侧（画面左侧）
        mouseRightBtn = new Border {
            CornerRadius = new CornerRadius(0, 0, 0, 10),
            Background = keyBgBrush,
            BorderBrush = padBdBrush,
            BorderThickness = new Thickness(0, 0.8, 0.6, 0),
        };
        Grid.SetRow(mouseRightBtn, 1);
        Grid.SetColumn(mouseRightBtn, 0);

        mouseLeftBtn = new Border {
            CornerRadius = new CornerRadius(0, 0, 10, 0),
            Background = keyBgBrush,
            BorderBrush = padBdBrush,
            BorderThickness = new Thickness(0.6, 0.8, 0, 0),
        };
        Grid.SetRow(mouseLeftBtn, 1);
        Grid.SetColumn(mouseLeftBtn, 1);

        var wheel = new Border {
            Width = 3, Height = 7, CornerRadius = new CornerRadius(1.5),
            Background = padBdBrush, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center,
        };
        Grid.SetRow(wheel, 1);
        Grid.SetColumnSpan(wheel, 2);

        mouseGrid.Children.Add(palm);
        mouseGrid.Children.Add(mouseRightBtn);
        mouseGrid.Children.Add(mouseLeftBtn);
        mouseGrid.Children.Add(wheel);

        mouseBody = new Border {
            Width = 30, Height = 42, CornerRadius = new CornerRadius(12),
            BorderBrush = padBdBrush, BorderThickness = new Thickness(1.2),
            Background = keyBgBrush, Child = mouseGrid, RenderTransform = mouseSlide,
        };
        Canvas.SetLeft(mouseBody, 8);
        Canvas.SetTop(mouseBody, 12);
        mouseCanvas.Children.Add(mouseBody);
        mousePad.Child = mouseCanvas;
        Canvas.SetLeft(mousePad, 6);
        Canvas.SetTop(mousePad, 11);
        inputPad.Children.Add(mousePad);

        // 2. 画面右侧（角色左手侧）：正对角色方向的扁平迷你键盘
        const double kbLeft = 59;
        const double kbTop = 11;
        var kbBorder = new Border {
            Width = 151, Height = 68, CornerRadius = new CornerRadius(9),
            Background = new SolidColorBrush(Color.FromArgb(120, bd.R, bd.G, bd.B)),
            BorderBrush = padBdBrush, BorderThickness = new Thickness(1.0),
        };
        Canvas.SetLeft(kbBorder, kbLeft);
        Canvas.SetTop(kbBorder, kbTop);
        inputPad.Children.Add(kbBorder);

        const double unitW = 10.9;
        const double gap = 1.5;
        const double keyH = 10.6;
        double curY = kbTop + 4;
        foreach (var row in PadRowsFacingRole) {
            double curX = kbLeft + 4;
            foreach (var k in row) {
                double kw = k.WidthUnits * unitW + (k.WidthUnits > 1.2 ? (k.WidthUnits - 1) * gap : 0);
                var tb = new TextBlock {
                    Text = k.Label,
                    FontSize = k.Label.Length > 1 ? 6.2 : 7.2,
                    FontWeight = FontWeights.SemiBold,
                    Foreground = txtBrush,
                    HorizontalAlignment = HorizontalAlignment.Center,
                    VerticalAlignment = VerticalAlignment.Center,
                };
                var cap = new Border {
                    Width = kw, Height = keyH, CornerRadius = new CornerRadius(2.8),
                    Background = keyBgBrush, BorderBrush = padBdBrush, BorderThickness = new Thickness(0.8),
                    Child = tb, RenderTransform = new TranslateTransform(0, 0),
                };
                Canvas.SetLeft(cap, curX);
                Canvas.SetTop(cap, curY);
                inputPad.Children.Add(cap);
                keyCapBorders[k.Vk] = cap;
                keyCapTexts[k.Vk] = tb;
                keyCapCenters[k.Vk] = new Point(curX + kw * 0.5, curY + keyH * 0.5);
                curX += kw + gap;
            }
            curY += keyH + 1.8;
        }
        Point wasd;
        if (keyCapCenters.TryGetValue(0x57, out wasd)) kbRestPoint = kbTargetPoint = kbCurPoint = wasd;

        // 3. 皮套人仿真双手（细棕线稿 + 柔和肤色 + 主题色可爱袖口，叠加在键鼠正上方实时驱动）
        Brush lineBrush = new SolidColorBrush(Color.FromRgb(108, 74, 92));
        Brush sleeveBrush = new SolidColorBrush(Color.FromArgb(245, bg.R, bg.G, bg.B));
        Brush cuffBrush = new SolidColorBrush(accent);
        Brush skinBrush = new SolidColorBrush(Color.FromRgb(255, 232, 220));

        mouseArmPath = new System.Windows.Shapes.Path {
            Stroke = lineBrush, StrokeThickness = 1.5, Fill = sleeveBrush,
            StrokeLineJoin = PenLineJoin.Round,
        };
        kbArmPath = new System.Windows.Shapes.Path {
            Stroke = lineBrush, StrokeThickness = 1.5, Fill = sleeveBrush,
            StrokeLineJoin = PenLineJoin.Round,
        };
        inputPad.Children.Add(mouseArmPath);
        inputPad.Children.Add(kbArmPath);

        mouseHandPos = new TranslateTransform(29, 36);
        mouseHandVisual = BuildCuteHandVisual(skinBrush, lineBrush, cuffBrush, true);
        mouseHandVisual.RenderTransform = mouseHandPos;
        inputPad.Children.Add(mouseHandVisual);

        kbHandPos = new TranslateTransform(kbCurPoint.X, kbCurPoint.Y);
        kbHandRot = new RotateTransform(0);
        var kbGroup = new TransformGroup();
        kbGroup.Children.Add(kbHandRot);
        kbGroup.Children.Add(kbHandPos);
        kbHandVisual = BuildCuteHandVisual(skinBrush, lineBrush, cuffBrush, false);
        kbHandVisual.RenderTransform = kbGroup;
        inputPad.Children.Add(kbHandVisual);

        UpdateSimulatedHands(0);
        LayoutInputSyncPad();
    }

    static Canvas BuildCuteHandVisual(Brush skin, Brush outline, Brush cuffAccent, bool isMouseHand) {
        var hand = new Canvas { Width = 22, Height = 22 };
        // 袖口装饰环
        var cuff = new Border {
            Width = 16, Height = 6, CornerRadius = new CornerRadius(3),
            Background = cuffAccent, BorderBrush = outline, BorderThickness = new Thickness(1.1),
        };
        Canvas.SetLeft(cuff, -8);
        Canvas.SetTop(cuff, -13);
        hand.Children.Add(cuff);

        // 圆润 Q 版小手掌（面向下方键鼠）
        var palm = new Ellipse {
            Width = isMouseHand ? 19 : 17,
            Height = isMouseHand ? 17 : 15,
            Fill = skin,
            Stroke = outline,
            StrokeThickness = 1.3,
        };
        Canvas.SetLeft(palm, isMouseHand ? -9.5 : -8.5);
        Canvas.SetTop(palm, -9);
        hand.Children.Add(palm);

        // 两个精致小指节弧线点缀，让握鼠与敲键更有手部仿真层次
        var f1 = new Ellipse { Width = 5.5, Height = 7, Fill = skin, Stroke = outline, StrokeThickness = 1.1 };
        var f2 = new Ellipse { Width = 5.5, Height = 7, Fill = skin, Stroke = outline, StrokeThickness = 1.1 };
        Canvas.SetLeft(f1, -5.8); Canvas.SetTop(f1, 2.0);
        Canvas.SetLeft(f2, 0.6); Canvas.SetTop(f2, 2.0);
        hand.Children.Add(f1);
        hand.Children.Add(f2);
        return hand;
    }

    static Geometry BuildArmRibbon(Point shoulder, Point wrist, double halfStart, double halfEnd) {
        Vector dir = wrist - shoulder;
        double len = Math.Max(1.0, dir.Length);
        Vector perp = new Vector(-dir.Y / len, dir.X / len);
        Point sL = shoulder + perp * halfStart, sR = shoulder - perp * halfStart;
        Point wL = wrist + perp * halfEnd, wR = wrist - perp * halfEnd;
        var fig = new PathFigure { StartPoint = sL, IsClosed = true };
        fig.Segments.Add(new LineSegment(wL, true));
        fig.Segments.Add(new LineSegment(wR, true));
        fig.Segments.Add(new LineSegment(sR, true));
        return new PathGeometry(new[] { fig });
    }

    void UpdateSimulatedHands(double breathOffset) {
        if (mouseHandVisual == null || kbHandVisual == null) return;
        // 1. 画面左侧：角色右手紧握小鼠标，随小鼠标实时滑动与点击下压
        double mx = 6 + 8 + 15 + mouseOffsetX;
        double my = 11 + 12 + 18 + mouseOffsetY + mousePressDepth * 2.5 + breathOffset * 0.4;
        mouseHandPos.X = mx;
        mouseHandPos.Y = my;
        mouseArmPath.Data = BuildArmRibbon(new Point(64, -4), new Point(mx, my - 9), 9.0, 7.2);

        // 2. 画面右侧：角色左手精准移动到对应按下的键帽上方拍击
        double kx = kbCurPoint.X;
        double ky = kbCurPoint.Y - 4.5 + kbPressDepth * 4.5 + (1 - kbPressDepth) * breathOffset;
        kbHandPos.X = kx;
        kbHandPos.Y = ky;
        kbHandRot.Angle = Math.Max(-18, Math.Min(18, (kx - 146) * 0.25));
        kbArmPath.Data = BuildArmRibbon(new Point(136, -4), new Point(kx, ky - 9), 9.0, 7.0);
    }

    // 随桌宠尺寸和位置自动定位在角色前方底部
    void LayoutInputSyncPad() {
        if (inputPad == null) return;
        inputPad.Visibility = (inputSync && !preview && audition == null) ? Visibility.Visible : Visibility.Collapsed;
        if (inputPad.Visibility != Visibility.Visible || actors.Count == 0) return;
        var host = actors[0];
        double scale = Math.Max(0.68, Math.Min(1.6, host.Portrait.Width / 206.0));
        inputPad.RenderTransformOrigin = new Point(0.5, 1.0);
        inputPad.RenderTransform = new ScaleTransform(scale, scale);
        double left = host.Anchor.X - inputPad.Width * 0.5;
        double top = host.Anchor.Y + host.Portrait.Height * 0.5 - inputPad.Height + 2;
        Canvas.SetLeft(inputPad, Math.Max(2, Math.Min(Width - inputPad.Width - 2, left)));
        Canvas.SetTop(inputPad, Math.Max(2, Math.Min(Height - inputPad.Height - 2, top)));
    }

    // 开启键鼠同步模式时自动关闭散步、取消特殊动作与语音，专心仿真键鼠操作
    void SetInputSync(bool enabled) {
        inputSync = enabled;
        if (enabled) {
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
        Brush normalBg = new SolidColorBrush(Color.FromArgb(248, 255, 255, 255));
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
                tr.Y = 1.4;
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
            // 停手后柔和回到主键区上方
            kbTargetPoint = new Point(
                kbTargetPoint.X + (kbRestPoint.X - kbTargetPoint.X) * Math.Min(1.0, safeDt * 3.5),
                kbTargetPoint.Y + (kbRestPoint.Y - kbTargetPoint.Y) * Math.Min(1.0, safeDt * 3.5));
        }

        // 仿真左手高速弹簧移动到目标键帽位置
        double handFollow = 1.0 - Math.Exp(-safeDt / 0.032);
        kbCurPoint = new Point(
            kbCurPoint.X + (kbTargetPoint.X - kbCurPoint.X) * handFollow,
            kbCurPoint.Y + (kbTargetPoint.Y - kbCurPoint.Y) * handFollow);

        // 平面小鼠标左右键实时高亮与仿真右手按压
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

        // 平面小鼠标随真实鼠标移动方向在鼠标垫内同步滑动（按角色视角镜像 X/Y，让鼠标运动方向自然）
        NativePoint pt;
        if (GetCursorPos(out pt)) {
            if (hasLastCursor) {
                double dx = pt.X - lastCursorPos.X;
                double dy = pt.Y - lastCursorPos.Y;
                mouseOffsetX = Math.Max(-7.0, Math.Min(7.0, mouseOffsetX * 0.90 - dx * 0.07));
                mouseOffsetY = Math.Max(-9.0, Math.Min(9.0, mouseOffsetY * 0.90 + dy * 0.07));
                if (mouseSlide != null) {
                    mouseSlide.X = mouseOffsetX;
                    mouseSlide.Y = mouseOffsetY;
                }
            }
            lastCursorPos = pt;
            hasLastCursor = true;
        }

        // 同步驱动 Live2D 头部节奏与微倾（本体手臂保持平稳，由前景皮套人仿真双手承担精准键鼠动作）
        if (anyKeyEdge) {
            syncLeftArm = 0.25;
            syncHeadBounce = 0.72;
            syncHeadTilt = (latestKeyCenter.X - 135) * 0.012;
        }
        if (!pressed && !ContextMenu.IsOpen && (mLeftEdge || mRightEdge)) {
            syncRightArm = 0.25;
            syncHeadBounce = Math.Max(syncHeadBounce, 0.55);
            syncHeadTilt = -0.35;
        }

        UpdateSimulatedHands(Math.Sin(syncAnimPhase * 2.6) * 1.4);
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
