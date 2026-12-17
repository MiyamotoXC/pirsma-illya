using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Automation;

internal partial class Pet {
    Window preferences;
    TextBlock weatherNote;
    Slider sizeControl;
    CheckBox pinControl,walkControl,muteControl,inputSyncControl;
    MenuItem pinShortcut,walkShortcut,muteShortcut,inputSyncShortcut;
    bool testingSettings;
    int settingsPage;
    void SaveStatus(bool ok){
        if(preferences!=null)Pref<TextBlock>("saved").Text=ok?"✓  已自动保存":"保存失败，请检查权限";
    }
    int CheckSettings(){
        testingSettings=true;
        try{
            ShowActivated=false;Topmost=false;Show();
            OpenPreferences();
            var w=preferences;
            OpenPreferences();
            if(w!=preferences || w.ShowInTaskbar)return 2;
            var nav=Pref<ListBox>("navigation");
            SnapshotClock(w,"settings-desktop");
            if(w.ActualHeight>=626 && Pref<ScrollViewer>("viewport").ScrollableHeight>0)return 9;
            sizeControl.Value=120;
            if(Math.Abs(zoom-1.2)>.001)return 3;
            SetZoom(.95);
            if(sizeControl.Value!=95)return 4;
            walkControl.IsChecked=true;walkControl.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            if(!roaming || !walkShortcut.IsChecked)return 5;
            SetParty("illya+kuro+miyu");
            if(Pref<Canvas>("portraits").Children.Count!=3)return 6;
            SnapshotClock(w,"settings-team",1);
            for(int i=1;i<4;i++){
                nav.SelectedIndex=i;
                if(i==1 && muteControl==null || i==2 && weatherNote==null)return 7;
                SnapshotClock(w,"settings-"+i,1);
            }
            w.Close();
            if(preferences!=null)return 8;
            Close();return 0;
        }catch(Exception e){Console.WriteLine(e);return 1;}
    }
    T Pref<T>(string key) where T:class {return Part<T>(preferences,key);}
    void OpenPreferences(){
        if(preferences!=null){preferences.Activate();return;}
        using(var input=Assembly.GetExecutingAssembly().GetManifestResourceStream("Settings.xaml"))
            preferences=(Window)XamlReader.Load(input);
        var w=preferences;
        w.Owner=this;
        w.Topmost=Topmost;
        w.Title=productName+" · 桌宠设置";
        w.Height=Math.Min(w.Height,SystemParameters.WorkArea.Height);
        if(SystemParameters.WorkArea.Width<w.Width){
            double scale=SystemParameters.WorkArea.Width/w.Width;
            ((FrameworkElement)w.Content).LayoutTransform=new ScaleTransform(scale,scale);
            w.Width=SystemParameters.WorkArea.Width;
        }
        Pref<TextBlock>("brandText").Text=productName;
        Pref<Border>("sidebarBg").Background=ThemeGradient(new Point(.5,1));
        Pref<Border>("hero").Background=ThemeGradient(new Point(1,.45));
        SetAppPortrait(Pref<ImageBrush>("avatar"));
        foreach(string key in new[]{"brand","titleBar"}){
            Pref<DockPanel>(key).MouseLeftButtonDown+=delegate(object sender,MouseButtonEventArgs args){
                if(args.LeftButton==MouseButtonState.Pressed)w.DragMove();
            };
        }
        Pref<Button>("closeSettings").Click+=delegate{w.Close();};
        Pref<Button>("shortcut").Click+=delegate{OpenClock();};
        Pref<Button>("choose").Click+=delegate{
            var choose=Pref<Button>("choose");
            var list=new ContextMenu{PlacementTarget=choose,Placement=PlacementMode.Bottom};
            foreach(string id in pictures.Keys.OrderBy(p=>p.Length-p.Replace("+","").Length)){
                string key=id;
                var item=new MenuItem{Header=PartyLabel(key),IsChecked=party==key,Padding=new Thickness(9,5,10,5)};
                item.Click+=delegate{SelectParty(key);};
                list.Items.Add(item);
            }
            list.IsOpen=true;
        };
        w.PreviewKeyDown+=delegate(object sender,KeyEventArgs args){
            if(args.Key==Key.Escape && !(args.OriginalSource is ComboBox && ((ComboBox)args.OriginalSource).IsDropDownOpen))w.Close();
        };
        w.Closed+=delegate{preferences=null;ClearPageRefs();};
        var nav=Pref<ListBox>("navigation");
        nav.SelectedIndex=settingsPage;
        nav.SelectionChanged+=delegate{ShowPage();};
        ShowPage();
        w.Show();w.Activate();
    }
    static void SetAppPortrait(ImageBrush portrait){
        try{
            using(var input=File.OpenRead(Path.ChangeExtension(Assembly.GetExecutingAssembly().Location,".ico"))){
                var frames=new IconBitmapDecoder(input,BitmapCreateOptions.PreservePixelFormat,BitmapCacheOption.OnLoad).Frames;
                portrait.ImageSource=frames.OrderByDescending(f=>f.PixelWidth).First();
            }
        }catch(Exception){
            using(var icon=System.Drawing.Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location)){
                if(icon!=null)portrait.ImageSource=System.Windows.Interop.Imaging.CreateBitmapSourceFromHIcon(icon.Handle,Int32Rect.Empty,BitmapSizeOptions.FromEmptyOptions());
            }
        }
    }
    string PartyLabel(string key){return String.Join(" ＋ ",key.Split('+').Select(id=>cast[id].name));}
    void UpdatePartyCard(){
        if(preferences==null)return;
        if(settingsPage==1)ShowPage();
        Pref<TextBlock>("roster").Text=PartyLabel(party);
        var canvas=Pref<Canvas>("portraits");
        canvas.Children.Clear();
        int count=actors.Count;
        for(int i=0;i<count;i++){
            double height=count==1?262:count==2?209:168;
            var actor=actors[i];
            var img=new Image{Source=actor.Still,Height=height,Width=height*actor.Still.PixelWidth/actor.Still.PixelHeight};
            RenderOptions.SetBitmapScalingMode(img,BitmapScalingMode.HighQuality);
            Canvas.SetLeft(img,132+(i-(count-1)*.5)*(count==2?111:80)-img.Width*.5);
            Canvas.SetTop(img,5+(count==3 && i!=1?12:0));canvas.Children.Add(img);
        }
    }
    void ClearPageRefs(){pinControl=walkControl=muteControl=inputSyncControl=null;sizeControl=null;weatherNote=null;}
    void SyncPreferences(){
        if(pinShortcut!=null)pinShortcut.IsChecked=Topmost;
        if(walkShortcut!=null)walkShortcut.IsChecked=roaming;
        if(muteShortcut!=null)muteShortcut.IsChecked=!sound;
        if(inputSyncShortcut!=null)inputSyncShortcut.IsChecked=inputSync;
        if(magicWindow!=null)magicWindow.Topmost=Topmost;
        if(preferences==null)return;
        preferences.Topmost=Topmost;
        if(pinControl!=null)pinControl.IsChecked=Topmost;
        if(walkControl!=null)walkControl.IsChecked=roaming;
        if(muteControl!=null)muteControl.IsChecked=!sound;
        if(inputSyncControl!=null)inputSyncControl.IsChecked=inputSync;
        if(sizeControl!=null && Math.Abs(sizeControl.Value-zoom*100)>.01)sizeControl.Value=zoom*100;
    }
    static Button Choice(string caption,Action action){
        var b=new Button{Content=caption,VerticalAlignment=VerticalAlignment.Center};
        b.Click+=delegate{action();};
        return b;
    }
    static StackPanel Group(params FrameworkElement[] items){
        var p=new StackPanel{Orientation=Orientation.Horizontal,VerticalAlignment=VerticalAlignment.Center};
        foreach(var x in items){if(p.Children.Count>0)x.Margin=new Thickness(8,0,0,0);p.Children.Add(x);}
        return p;
    }
    CheckBox Switch(string label,bool value,Action<bool> change){
        var box=new CheckBox{IsChecked=value,ToolTip=label};
        AutomationProperties.SetName(box,label);
        box.Click+=delegate{change(box.IsChecked==true);SyncPreferences();Save();};
        return box;
    }
    StackPanel Card(){
        var p=new StackPanel();
        Pref<StackPanel>("rows").Children.Add(new Border{Background=Brushes.White,BorderBrush=new SolidColorBrush(Color.FromRgb(235,227,240)),
            BorderThickness=new Thickness(1),CornerRadius=new CornerRadius(15),Padding=new Thickness(19,2,19,2),Margin=new Thickness(0,0,0,14),Child=p});
        return p;
    }
    TextBlock Row(StackPanel group,string label,string note,FrameworkElement control){
        if(group.Children.Count>0)group.Children.Add(new Border{Height=1,Background=new SolidColorBrush(Color.FromRgb(242,236,245))});
        var panel=new DockPanel{MinHeight=67,Margin=new Thickness(0,2,0,2)};
        DockPanel.SetDock(control,Dock.Right);panel.Children.Add(control);
        var info=new StackPanel{VerticalAlignment=VerticalAlignment.Center,Margin=new Thickness(0,8,12,8)};
        info.Children.Add(new TextBlock{Text=label,FontSize=15,FontWeight=FontWeights.SemiBold});
        var sub=new TextBlock{Text=note,Foreground=new SolidColorBrush(Color.FromRgb(121,105,132)),FontSize=12,TextWrapping=TextWrapping.Wrap,Margin=new Thickness(0,5,0,0)};
        info.Children.Add(sub);panel.Children.Add(info);group.Children.Add(panel);return sub;
    }
    Slider ScaleRow(StackPanel panel,string name,string help,double value,int max,Action<double> apply){
        var slider=new Slider{Minimum=50,Maximum=max,Value=value*100,Width=181,SmallChange=5,LargeChange=10,TickFrequency=1,IsSnapToTickEnabled=true};
        AutomationProperties.SetName(slider,name);
        var text=new TextBlock{Text=Math.Round(slider.Value)+"%",Width=50,FontWeight=FontWeights.SemiBold,
            VerticalAlignment=VerticalAlignment.Center,TextAlignment=TextAlignment.Right,Foreground=new SolidColorBrush(Color.FromRgb(181,48,111))};
        slider.AddHandler(Thumb.DragCompletedEvent,new DragCompletedEventHandler(delegate{Save();}));
        slider.ValueChanged+=delegate{
            text.Text=Math.Round(slider.Value)+"%";
            apply(slider.Value/100);
        };
        Row(panel,name,help,Group(slider,text));
        return slider;
    }
    void ShowPage(){
        var nav=Pref<ListBox>("navigation");
        if(nav.SelectedIndex<0)return;
        settingsPage=nav.SelectedIndex;
        ClearPageRefs();
        Pref<TextBlock>("pageName").Text=(string)((ListBoxItem)nav.SelectedItem).Content;
        Pref<StackPanel>("rows").Children.Clear();
        Pref<ScrollViewer>("viewport").ScrollToTop();
        Pref<Border>("hero").Visibility=settingsPage==0?Visibility.Visible:Visibility.Collapsed;
        var p=Card();
        if(settingsPage==0){
            UpdatePartyCard();
            sizeControl=ScaleRow(p,"桌宠大小","也可按住 Ctrl 滚动鼠标滚轮",zoom,250,delegate(double v){if(Math.Abs(v-zoom)>.0001)SetZoom(v,!(Mouse.Captured is Thumb));});
            pinControl=Switch("置顶",Topmost,delegate(bool v){Topmost=v;});
            Row(p,"始终置顶","让桌宠显示在其他窗口上方",pinControl);
            p=Card();
            walkControl=Switch("散步",roaming,delegate(bool v){roaming=v;if(v && inputSync)SetInputSync(false);});
            Row(p,"自动散步","角色会独立走动、休息和互动",walkControl);
            ScaleRow(p,"散步速度","100% 为默认速度",walkSpeed,200,delegate(double v){walkSpeed=v;if(!(Mouse.Captured is Thumb))Save();});
            inputSyncControl=Switch("键鼠同步模式",inputSync,SetInputSync);
            Row(p,"键鼠同步模式","开启后自动暂停散步、特殊动作与随机语音，专心在桌前以仿真双手实时敲击对应按键与移动点击鼠标",inputSyncControl);
        }else if(settingsPage==1){
            muteControl=Switch("静音",!sound,SetMute);
            Row(p,"静音","同时关闭角色语音和时钟铃声，保留字幕与动作",muteControl);
            Row(p,"其他应用使用时自动静音","检测到游戏、视频等其他应用全屏或播放音频时自动静音角色语音（排除 Wallpaper Engine，闹钟提醒不受影响）",Switch("自动静音",autoMute,delegate(bool v){autoMute=v;if(v && ShouldAutoMuteVoice())StopVoice();}));
            Row(p,"特殊语音","由当前阵容中的角色播放",Group(
                Choice("分时问候",delegate{opening=false;Welcome(false);}),
                Choice("生日祝福",delegate{Speak(NextSpeaker(),"birthday");}),
                Choice("自定义台词",delegate{
                    var actor=actors.Find(a=>a.Person.lines.Any(l=>l.events.Contains("custom")));
                    if(actor!=null)Speak(actor,"custom");else Say("当前角色没有自定义台词。");
                })));
            var buttons=actors.Where(a=>magicVoices.ContainsKey(a.Person.id)).Select(a=>
                (FrameworkElement)Choice(a.Person.name,delegate{
                    if(TryMagic(a,true))preferences.Close();
                })).ToArray();
            if(buttons.Length>0)Row(p,"星光特技","播放当前角色的专属动作与台词",Group(buttons));
            Row(p,"语音台词","查看日文台词、中文释义和对应音频路径",Choice("查看全部台词",delegate{OpenPath(Path.Combine(home,"语音台词.txt"));}));
            p=Card();
            Row(p,"星光时钟","管理办事提醒和倒计时",Choice("打开时钟",OpenClock));
            Row(p,"闹钟铃声","选择内置铃声、调节音量或导入本地音乐",Choice("铃声与音量",delegate{
                OpenClock();
                if(planner!=null){var panel=Part<Expander>(planner,"bellPanel");panel.IsExpanded=true;panel.UpdateLayout();panel.BringIntoView();}
            }));
        }else if(settingsPage==2){
            Row(p,"节日问候","在元旦、圣诞节等日期使用节日台词",Switch("节日问候",holiday,delegate(bool v){holiday=v;}));
            BirthdayRow(p);
            p=Card();
            var weatherToggle=Switch("自动定位与天气问候",locate,EnableWeather);
            Row(p,"自动定位与天气问候","通过 Windows 定位，向 Open-Meteo 发送保留一位小数的经纬度。桌宠不保存坐标。",weatherToggle);
            weatherNote=Row(p,"当前天气",weatherStatus,Choice("刷新天气",delegate{
                if(locate){nextWeather=DateTime.MinValue;RefreshWeather();}
                else weatherNote.Text="请先开启自动定位与天气问候。";
            }));
            Row(p,"系统定位权限","在 Windows 设置中管理位置服务",Choice("打开位置设置",delegate{OpenPath("ms-settings:privacy-location");}));
        }else{
            Row(p,"角色制作台","导入立绘、调整动作并发布角色包",Choice("打开制作台",OpenStudio));
            Row(p,"图片素材库","浏览本地图库中的立绘和海报",Choice("浏览图库",OpenGallery));
            Row(p,"角色包","查看已发布的角色版本",Choice("打开文件夹",delegate{OpenPath(Path.Combine(home,"角色包"));}));
            Row(p,"使用说明","查看快捷操作、时钟与自定义桌宠指南",Choice("查看说明",delegate{OpenPath(Path.Combine(home,"使用说明.md"));}));
        }
    }
    void BirthdayRow(StackPanel p){
        var m=new ComboBox{Width=73,Height=33,VerticalContentAlignment=VerticalAlignment.Center};
        var d=new ComboBox{Width=73,Height=33,VerticalContentAlignment=VerticalAlignment.Center};
        for(int i=1;i<=12;i++)m.Items.Add(i+" 月");
        m.SelectionChanged+=delegate{
            int selected=Math.Max(1,d.SelectedIndex+1);
            d.Items.Clear();
            int count=DateTime.DaysInMonth(2000,m.SelectedIndex+1);
            for(int i=1;i<=count;i++)d.Items.Add(i+" 日");
            d.SelectedIndex=Math.Min(selected,count)-1;
        };
        var has=ValidBirthday(birthdayMonth,birthdayDay);
        m.SelectedIndex=(has?birthdayMonth:DateTime.Today.Month)-1;d.SelectedIndex=(has?birthdayDay:DateTime.Today.Day)-1;
        var enabled=Switch("生日祝福",has,delegate(bool on){
            birthdayMonth=on?m.SelectedIndex+1:0;birthdayDay=on?d.SelectedIndex+1:0;
        });
        SelectionChangedEventHandler update=delegate{
            if(enabled.IsChecked!=true || d.SelectedIndex<0)return;
            birthdayMonth=m.SelectedIndex+1;birthdayDay=d.SelectedIndex+1;Save();
        };
        m.SelectionChanged+=update;d.SelectionChanged+=update;
        Row(p,"生日祝福","先选择月日再开启，关闭即清除生日",Group(m,d,enabled));
    }
}
