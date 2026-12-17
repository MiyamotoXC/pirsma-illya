using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;

// 平面虚拟键鼠同步模式：在角色桌前展示扁平化迷你键盘与鼠标，实时逐键高亮按下并驱动角色对应手部敲击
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

    // 平面虚拟键鼠视觉元素
    Canvas inputPad;
    readonly Dictionary<int, Border> keyCapBorders = new Dictionary<int, Border>();
    readonly Dictionary<int, TextBlock> keyCapTexts = new Dictionary<int, TextBlock>();
    readonly Dictionary<int, bool> keyCapLeftSide = new Dictionary<int, bool>();
    Border mouseLeftBtn, mouseRightBtn, mouseBody;
    TranslateTransform mouseSlide;
    double mouseOffsetX, mouseOffsetY;
    NativePoint lastCursorPos;
    bool hasLastCursor;

    sealed class KeyDef {
        public int Vk;
        public string Label;
        public double WidthUnits;
        public bool IsLeft;
        public KeyDef(int vk, string label, double w, bool left) {
            Vk = vk; Label = label; WidthUnits = w; IsLeft = left;
        }
    }

    static readonly KeyDef[][] PadRows = {
        new[] {
            new KeyDef(0x31,"1",1,true), new KeyDef(0x32,"2",1,true), new KeyDef(0x33,"3",1,true),
            new KeyDef(0x34,"4",1,true), new KeyDef(0x35,"5",1,true), new KeyDef(0x36,"6",1,false),
            new KeyDef(0x37,"7",1,false), new KeyDef(0x38,"8",1,false), new KeyDef(0x39,"9",1,false),
            new KeyDef(0x30,"0",1,false), new KeyDef(0x08,"←",1.4,false),
        },
        new[] {
            new KeyDef(0x51,"Q",1,true), new KeyDef(0x57,"W",1,true), new KeyDef(0x45,"E",1,true),
            new KeyDef(0x52,"R",1,true), new KeyDef(0x54,"T",1,true), new KeyDef(0x59,"Y",1,false),
            new KeyDef(0x55,"U",1,false), new KeyDef(0x49,"I",1,false), new KeyDef(0x4F,"O",1,false),
            new KeyDef(0x50,"P",1,false), new KeyDef(0x0D,"↵",1.4,false),
        },
        new[] {
            new KeyDef(0x41,"A",1,true), new KeyDef(0x53,"S",1,true), new KeyDef(0x44,"D",1,true),
            new KeyDef(0x46,"F",1,true), new KeyDef(0x47,"G",1,true), new KeyDef(0x48,"H",1,false),
            new KeyDef(0x4A,"J",1,false), new KeyDef(0x4B,"K",1,false), new KeyDef(0x4C,"L",1,false),
            new KeyDef(0xBA,";",1,false), new KeyDef(0x26,"↑",1.4,false),
        },
        new[] {
            new KeyDef(0xA0,"⇧",1.3,true), new KeyDef(0x5A,"Z",1,true), new KeyDef(0x58,"X",1,true),
            new KeyDef(0x43,"C",1,true), new KeyDef(0x56,"V",1,true), new KeyDef(0x42,"B",1,true),
            new KeyDef(0x4E,"N",1,false), new KeyDef(0x4D,"M",1,false), new KeyDef(0x25,"←",1,false),
            new KeyDef(0x28,"↓",1,false), new KeyDef(0x27,"→",1.1,false),
        },
        new[] {
            new KeyDef(0xA2,"Ctrl",1.6,true), new KeyDef(0x12,"Alt",1.4,true),
            new KeyDef(0x20,"Space",5.4,true),
            new KeyDef(0xBC,",",1.4,false), new KeyDef(0xBE,".",1.6,false),
        },
    };

    void InitInputSyncPad() {
        if (inputPad != null) return;
        inputPad = new Canvas {
            Width = 212,
            Height = 76,
            IsHitTestVisible = false,
            Visibility = inputSync ? Visibility.Visible : Visibility.Collapsed,
        };
        Panel.SetZIndex(inputPad, 5);
        stage.Children.Add(inputPad);
        RebuildInputSyncPadVisuals();
    }

    // 按当前作品主题配色构建/刷新扁平平面虚拟键鼠
    void RebuildInputSyncPadVisuals() {
        if (inputPad == null) return;
        inputPad.Children.Clear();
        keyCapBorders.Clear();
        keyCapTexts.Clear();
        keyCapLeftSide.Clear();

        Color bg = ParseColor(theme != null ? theme.bubbleBg : "#FFF8FB", Color.FromRgb(255, 248, 251));
        Color bd = ParseColor(theme != null ? theme.bubbleBorder : "#DEABC2", Color.FromRgb(222, 171, 194));
        Color txt = ParseColor(theme != null ? theme.text : "#5E354E", Color.FromRgb(94, 53, 78));
        Color keyBg = Color.FromArgb(245, 255, 255, 255);
        Brush padBgBrush = new SolidColorBrush(Color.FromArgb(232, bg.R, bg.G, bg.B));
        Brush padBdBrush = new SolidColorBrush(bd);
        Brush keyBgBrush = new SolidColorBrush(keyBg);
        Brush txtBrush = new SolidColorBrush(txt);

        // 1. 左侧平面键盘底座
        var kbBorder = new Border {
            Width = 158,
            Height = 72,
            CornerRadius = new CornerRadius(10),
            Background = padBgBrush,
            BorderBrush = padBdBrush,
            BorderThickness = new Thickness(1.2),
            Padding = new Thickness(4),
            Effect = new DropShadowEffect { BlurRadius = 8, ShadowDepth = 2, Opacity = 0.18, Color = Color.FromRgb(60, 40, 70) },
        };
        var rowsPanel = new StackPanel { Orientation = Orientation.Vertical };
        const double unitW = 11.4;
        const double gap = 1.6;
        foreach (var row in PadRows) {
            var rp = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 1.6) };
            foreach (var k in row) {
                double kw = k.WidthUnits * unitW + (k.WidthUnits > 1.2 ? (k.WidthUnits - 1) * gap : 0);
                var tb = new TextBlock {
                    Text = k.Label,
                    FontSize = k.Label.Length > 1 ? 6.5 : 7.5,
                    FontWeight = FontWeights.SemiBold,
                    Foreground = txtBrush,
                    HorizontalAlignment = HorizontalAlignment.Center,
                    VerticalAlignment = VerticalAlignment.Center,
                };
                var cap = new Border {
                    Width = kw,
                    Height = 11.2,
                    Margin = new Thickness(0, 0, gap, 0),
                    CornerRadius = new CornerRadius(3),
                    Background = keyBgBrush,
                    BorderBrush = padBdBrush,
                    BorderThickness = new Thickness(0.8),
                    Child = tb,
                    RenderTransform = new TranslateTransform(0, 0),
                };
                rp.Children.Add(cap);
                keyCapBorders[k.Vk] = cap;
                keyCapTexts[k.Vk] = tb;
                keyCapLeftSide[k.Vk] = k.IsLeft;
            }
            rowsPanel.Children.Add(rp);
        }
        kbBorder.Child = rowsPanel;
        Canvas.SetLeft(kbBorder, 0);
        Canvas.SetTop(kbBorder, 2);
        inputPad.Children.Add(kbBorder);

        // 2. 右侧平面鼠标垫与扁平小鼠标
        var mousePad = new Border {
            Width = 48,
            Height = 72,
            CornerRadius = new CornerRadius(10),
            Background = padBgBrush,
            BorderBrush = padBdBrush,
            BorderThickness = new Thickness(1.2),
            ClipToBounds = true,
            Effect = new DropShadowEffect { BlurRadius = 8, ShadowDepth = 2, Opacity = 0.18, Color = Color.FromRgb(60, 40, 70) },
        };
        var mouseCanvas = new Canvas { Width = 46, Height = 70 };
        mouseSlide = new TranslateTransform(0, 0);

        // 扁平小鼠标机身（上半左/右键 + 滚轮 + 下半掌托）
        var mouseGrid = new Grid { Width = 30, Height = 44 };
        mouseGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(20) });
        mouseGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(24) });
        mouseGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        mouseGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        mouseLeftBtn = new Border {
            CornerRadius = new CornerRadius(11, 0, 0, 0),
            Background = keyBgBrush,
            BorderBrush = padBdBrush,
            BorderThickness = new Thickness(0, 0, 0.6, 0.8),
        };
        Grid.SetRow(mouseLeftBtn, 0);
        Grid.SetColumn(mouseLeftBtn, 0);

        mouseRightBtn = new Border {
            CornerRadius = new CornerRadius(0, 11, 0, 0),
            Background = keyBgBrush,
            BorderBrush = padBdBrush,
            BorderThickness = new Thickness(0.6, 0, 0, 0.8),
        };
        Grid.SetRow(mouseRightBtn, 0);
        Grid.SetColumn(mouseRightBtn, 1);

        var wheel = new Border {
            Width = 3.2,
            Height = 8,
            CornerRadius = new CornerRadius(1.6),
            Background = padBdBrush,
            HorizontalAlignment = HorizontalAlignment.Center,
            VerticalAlignment = VerticalAlignment.Center,
        };
        Grid.SetRow(wheel, 0);
        Grid.SetColumnSpan(wheel, 2);

        var palm = new Border {
            CornerRadius = new CornerRadius(0, 0, 12, 12),
            Background = keyBgBrush,
        };
        Grid.SetRow(palm, 1);
        Grid.SetColumnSpan(palm, 2);

        mouseGrid.Children.Add(mouseLeftBtn);
        mouseGrid.Children.Add(mouseRightBtn);
        mouseGrid.Children.Add(wheel);
        mouseGrid.Children.Add(palm);

        mouseBody = new Border {
            Width = 32,
            Height = 46,
            CornerRadius = new CornerRadius(13),
            BorderBrush = padBdBrush,
            BorderThickness = new Thickness(1.2),
            Background = keyBgBrush,
            Child = mouseGrid,
            RenderTransform = mouseSlide,
        };
        Canvas.SetLeft(mouseBody, 7);
        Canvas.SetTop(mouseBody, 12);
        mouseCanvas.Children.Add(mouseBody);
        mousePad.Child = mouseCanvas;
        Canvas.SetLeft(mousePad, 163);
        Canvas.SetTop(mousePad, 2);
        inputPad.Children.Add(mousePad);
        LayoutInputSyncPad();
    }

    // 随桌宠尺寸和位置自动定位在角色前方底部
    void LayoutInputSyncPad() {
        if (inputPad == null) return;
        inputPad.Visibility = (inputSync && !preview && audition == null) ? Visibility.Visible : Visibility.Collapsed;
        if (inputPad.Visibility != Visibility.Visible || actors.Count == 0) return;
        var host = actors[0];
        double scale = Math.Max(0.65, Math.Min(1.55, host.Portrait.Width / 210.0));
        inputPad.RenderTransformOrigin = new Point(0.5, 1.0);
        inputPad.RenderTransform = new ScaleTransform(scale, scale);
        double left = host.Anchor.X - inputPad.Width * 0.5;
        double top = host.Anchor.Y + host.Portrait.Height * 0.5 - inputPad.Height + 2;
        Canvas.SetLeft(inputPad, Math.Max(2, Math.Min(Width - inputPad.Width - 2, left)));
        Canvas.SetTop(inputPad, Math.Max(2, Math.Min(Height - inputPad.Height - 2, top)));
    }

    void SetInputSync(bool enabled) {
        inputSync = enabled;
        if (!enabled) {
            syncLeftArm = syncRightArm = syncHeadBounce = syncHeadTilt = 0;
            Array.Clear(prevKeyDown, 0, prevKeyDown.Length);
        }
        LayoutInputSyncPad();
    }

    void PollInputSync(double dt) {
        if (!inputSync || preview || audition != null) {
            syncLeftArm = syncRightArm = syncHeadBounce = syncHeadTilt = 0;
            return;
        }
        if (inputPad == null) InitInputSyncPad();
        LayoutInputSyncPad();

        double decay = Math.Exp(-Math.Max(0.001, dt) / 0.13);
        syncLeftArm *= decay;
        syncRightArm *= decay;
        syncHeadBounce *= decay;
        syncHeadTilt *= decay;

        Color accent = ParseColor(theme != null ? theme.accent : "#C83A77", Color.FromRgb(200, 58, 119));
        Color txt = ParseColor(theme != null ? theme.text : "#5E354E", Color.FromRgb(94, 53, 78));
        Brush activeBg = new SolidColorBrush(accent);
        Brush normalBg = new SolidColorBrush(Color.FromArgb(245, 255, 255, 255));
        Brush activeFg = Brushes.White;
        Brush normalFg = new SolidColorBrush(txt);

        bool leftHit = false, rightHit = false;
        bool leftHeld = false, rightHeld = false;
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
                if (vk == 0x20) { leftHeld = rightHeld = true; }
                else if (keyCapLeftSide[vk]) leftHeld = true;
                else rightHeld = true;
            } else {
                cap.Background = normalBg;
                tb.Foreground = normalFg;
                tr.Y = 0;
            }
            if (edge) {
                if (vk == 0x20) { leftHit = rightHit = true; }
                else if (keyCapLeftSide[vk]) leftHit = true;
                else rightHit = true;
            }
        }

        // 平面小鼠标左右键实时高亮与点击手势反馈
        bool mLeft = (GetAsyncKeyState(0x01) & 0x8000) != 0;
        bool mRight = (GetAsyncKeyState(0x02) & 0x8000) != 0;
        bool mLeftEdge = mLeft && !prevKeyDown[0x01];
        bool mRightEdge = mRight && !prevKeyDown[0x02];
        prevKeyDown[0x01] = mLeft;
        prevKeyDown[0x02] = mRight;
        if (mouseLeftBtn != null) mouseLeftBtn.Background = mLeft ? activeBg : normalBg;
        if (mouseRightBtn != null) mouseRightBtn.Background = mRight ? activeBg : normalBg;

        // 平面小鼠标在鼠标垫内跟随鼠标移动方向平滑滑动
        NativePoint pt;
        if (GetCursorPos(out pt)) {
            if (hasLastCursor) {
                double dx = pt.X - lastCursorPos.X;
                double dy = pt.Y - lastCursorPos.Y;
                mouseOffsetX = Math.Max(-5.5, Math.Min(5.5, mouseOffsetX * 0.88 + dx * 0.06));
                mouseOffsetY = Math.Max(-8.0, Math.Min(8.0, mouseOffsetY * 0.88 + dy * 0.06));
                if (mouseSlide != null) {
                    mouseSlide.X = mouseOffsetX;
                    mouseSlide.Y = mouseOffsetY;
                }
            }
            lastCursorPos = pt;
            hasLastCursor = true;
        }

        if (!pressed && !ContextMenu.IsOpen) {
            if (mLeftEdge) {
                syncRightArm = 1.0;
                syncHeadBounce = 0.85;
                syncHeadTilt = 0.35;
            } else if (mLeft) {
                syncRightArm = Math.Max(syncRightArm, 0.55);
            }
            if (mRightEdge) {
                syncLeftArm = 1.0;
                syncHeadBounce = 0.65;
                syncHeadTilt = -0.5;
            }
        }

        if (leftHit && rightHit) {
            syncLeftArm = 0.96;
            syncRightArm = 0.96;
            syncHeadBounce = 1.0;
            syncHeadTilt = 0.35;
        } else if (leftHit) {
            syncLeftArm = 1.0;
            syncHeadBounce = Math.Max(syncHeadBounce, 0.72);
            syncHeadTilt = -0.6;
        } else if (rightHit) {
            syncRightArm = 1.0;
            syncHeadBounce = Math.Max(syncHeadBounce, 0.72);
            syncHeadTilt = 0.6;
        }
        if (leftHeld) syncLeftArm = Math.Max(syncLeftArm, 0.48);
        if (rightHeld) syncRightArm = Math.Max(syncRightArm, 0.48);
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
