using System;
using System.IO;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Threading;
using System.Media;
using System.Globalization;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading;

internal partial class Pet : Window
{
    readonly Dictionary<string,string> prefs = new Dictionary<string,string>();
    readonly string settings = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), productName=="魔伊"?"IllyaPet":Path.Combine("CustomDesktopPet",productName), "settings.txt");
    readonly TextBlock message = new TextBlock();
    readonly Border bubble = new Border();
    sealed class ProductTheme {
        public string accent {get;set;}
        public string accent2 {get;set;}
        public string grad1 {get;set;}
        public string grad2 {get;set;}
        public string grad3 {get;set;}
        public string bubbleBg {get;set;}
        public string bubbleBorder {get;set;}
        public string text {get;set;}
        public double? bubbleRadius {get;set;}
        public double? bubbleBorderWidth {get;set;}
        public double? bubbleOpacity {get;set;}
        public double? bubbleFontSize {get;set;}
        public bool? bubbleShadow {get;set;}
    }
    ProductTheme theme;
    static Color ParseColor(string hex,Color fallback){
        try{return (Color)ColorConverter.ConvertFromString(hex);}catch(Exception){return fallback;}
    }
    void LoadTheme(){
        theme=new ProductTheme{
            accent="#C83A77",accent2="#9752B2",grad1="#FFE5EF",grad2="#F6ECFA",grad3="#E9E5FF",
            bubbleBg="#FFF8FB",bubbleBorder="#DEABC2",text="#5E354E",
            bubbleRadius=12,bubbleBorderWidth=1.0,bubbleOpacity=0.96,bubbleFontSize=13,bubbleShadow=true
        };
        string file=Path.Combine(home,"场景","theme.json");
        string sharedThemes=Path.Combine(project,"工作台","通用模板","themes.json");
        ProductTheme t=null;
        try{
            var js=new System.Web.Script.Serialization.JavaScriptSerializer();
            if(File.Exists(file))t=js.Deserialize<ProductTheme>(File.ReadAllText(file));
            else if(File.Exists(sharedThemes)){
                var arr=js.Deserialize<ProductTheme[]>(File.ReadAllText(sharedThemes));
                if(arr!=null && arr.Length>0)t=arr[0];
            }
            if(t!=null){
                if(!String.IsNullOrEmpty(t.accent))theme.accent=t.accent;
                if(!String.IsNullOrEmpty(t.accent2))theme.accent2=t.accent2;
                if(!String.IsNullOrEmpty(t.grad1))theme.grad1=t.grad1;
                if(!String.IsNullOrEmpty(t.grad2))theme.grad2=t.grad2;
                if(!String.IsNullOrEmpty(t.grad3))theme.grad3=t.grad3;
                if(!String.IsNullOrEmpty(t.bubbleBg))theme.bubbleBg=t.bubbleBg;
                if(!String.IsNullOrEmpty(t.bubbleBorder))theme.bubbleBorder=t.bubbleBorder;
                if(!String.IsNullOrEmpty(t.text))theme.text=t.text;
                if(t.bubbleRadius.HasValue)theme.bubbleRadius=Math.Max(2,Math.Min(24,t.bubbleRadius.Value));
                if(t.bubbleBorderWidth.HasValue)theme.bubbleBorderWidth=Math.Max(0,Math.Min(4,t.bubbleBorderWidth.Value));
                if(t.bubbleOpacity.HasValue)theme.bubbleOpacity=Math.Max(0.45,Math.Min(1.0,t.bubbleOpacity.Value));
                if(t.bubbleFontSize.HasValue)theme.bubbleFontSize=Math.Max(11,Math.Min(18,t.bubbleFontSize.Value));
                if(t.bubbleShadow.HasValue)theme.bubbleShadow=t.bubbleShadow.Value;
            }
        }catch(Exception){}
    }
    void ApplyBubbleTheme(){
        double rad=theme.bubbleRadius??12;
        double bw=theme.bubbleBorderWidth??1.0;
        double op=theme.bubbleOpacity??0.96;
        double fs=theme.bubbleFontSize??13;
        Color bg=ParseColor(theme.bubbleBg,Color.FromRgb(255,248,251));
        bubble.Width=196;
        bubble.CornerRadius=new CornerRadius(rad);
        bubble.Padding=new Thickness(11,7,11,7);
        bubble.Background=new SolidColorBrush(Color.FromArgb((byte)Math.Round(op*255),bg.R,bg.G,bg.B));
        bubble.BorderThickness=new Thickness(bw);
        bubble.BorderBrush=new SolidColorBrush(ParseColor(theme.bubbleBorder,Color.FromRgb(222,171,194)));
        bubble.Effect=(theme.bubbleShadow??true)
            ? new System.Windows.Media.Effects.DropShadowEffect{BlurRadius=10,ShadowDepth=2,Opacity=0.16,Color=Color.FromRgb(65,42,78)}
            : null;
        message.FontFamily=new FontFamily("Microsoft YaHei UI");
        message.FontSize=fs;
        message.TextWrapping=TextWrapping.Wrap;
        message.Foreground=new SolidColorBrush(ParseColor(theme.text,Color.FromRgb(94,53,78)));
    }
    LinearGradientBrush ThemeGradient(Point end){
        var b=new LinearGradientBrush{StartPoint=new Point(0,0),EndPoint=end};
        b.GradientStops.Add(new GradientStop(ParseColor(theme.grad1,Color.FromRgb(255,229,239)),0));
        b.GradientStops.Add(new GradientStop(ParseColor(theme.grad2,Color.FromRgb(246,236,250)),0.54));
        b.GradientStops.Add(new GradientStop(ParseColor(theme.grad3,Color.FromRgb(233,229,255)),1));
        return b;
    }
    readonly Stopwatch frameClock = Stopwatch.StartNew();
    double lastFrame;
    double nextFrame;
    void OnRendering(object sender,EventArgs args){
        // Resizing the transparent window can dispatch rendering before the new portraits have dimensions.
        if(changingCast)return;
        double now=frameClock.Elapsed.TotalSeconds;
        if(now+.001<nextFrame)return;
        nextFrame=Math.Max(now-.008,nextFrame)+1.0/60;
        Tick();
    }
    DateTime bubbleUntil;
    bool roaming, holiday, sound, dragging, pressed;
    Point origin, grab;
    Point singlePosition, dragStart;
    double zoom=1;
    double walkSpeed=1;
    bool restart;
    int birthdayMonth,birthdayDay;
    DateTime lastBirthdayGreeting;
    readonly string audition,curveDraft;
    DateTime previewBegan;
    public Pet(bool preview,string testParty=null,string audition=null,string curveDraft=null)
    {
        this.audition=audition;
        this.curveDraft=curveDraft;
        this.preview=preview;
        production=!preview && testParty==null;
        ShowInTaskbar=false;
        if (!preview && testParty==null && File.Exists(settings))
        {
            try { foreach (string line in File.ReadAllLines(settings)) { int i=line.IndexOf('='); if(i>0) prefs[line.Substring(0,i)] = line.Substring(i+1); } }
            catch(IOException) {} catch(UnauthorizedAccessException) {}
        }
        welcomeIndex=(int)Math.Max(0,Math.Min(30000,Number("welcomeIndex",0)));
        Title=productName+" · 自定义桌宠"; Width=220; Height=282;
        WindowStyle=WindowStyle.None; AllowsTransparency=true; Background=Brushes.Transparent;
        ResizeMode=ResizeMode.NoResize; Topmost=Flag("top",true);
        zoom=Math.Max(.5,Math.Min(2.5,Number("zoomV2",1)));
        walkSpeed=Math.Max(.5,Math.Min(2,Number("walkSpeed",1)));
        roaming=Flag("walk",false); holiday=Flag("holiday",true); sound=testParty==null && Flag("voice",true); autoMute=Flag("autoMute",true); inputSync=Flag("inputSync",false);
        birthdayMonth=(int)Number("birthdayMonth",0);
        birthdayDay=(int)Number("birthdayDay",0);
        string birthdayStamp;
        if(prefs.TryGetValue("birthdayGreeting",out birthdayStamp))
            DateTime.TryParseExact(birthdayStamp,"yyyy-MM-dd",CultureInfo.InvariantCulture,DateTimeStyles.None,out lastBirthdayGreeting);
        WindowStartupLocation=WindowStartupLocation.Manual;
        Rect area=SystemParameters.WorkArea;
        Left=Number("x",area.Right-Width-32); Top=Number("y",area.Bottom-Height-18); Clamp();
        LoadTheme();
        Content=stage;
        UseLayoutRounding=true;
        ApplyBubbleTheme();
        bubble.Child=message;
        Canvas.SetLeft(bubble,12); Canvas.SetTop(bubble,8); stage.Children.Add(bubble);
        ContextMenu menu=new ContextMenu(); ContextMenu=menu;
        LoadCast(testParty);
        InitInputSyncPad();
        LoadWelcomes();
        LoadMagic();
        muteShortcut=Toggle(menu,"静音",!sound,SetMute);
        Item(menu,"设置",OpenPreferences);
        locate=Flag("openMeteoOptIn",false);
        weatherStatus=locate?"等待系统定位":"天气问候已关闭";
        PreviewMouseWheel+=delegate(object sender,MouseWheelEventArgs e){
            if((Keyboard.Modifiers&ModifierKeys.Control)==0 || e.Delta==0)return;
            SetZoom(Math.Round(zoom*Math.Pow(1.1,e.Delta/120.0),2));
            e.Handled=true;
        };
        Item(menu,"星光时钟 · 提醒与计时",OpenClock);
        pinShortcut=Toggle(menu,"置顶",Topmost,delegate(bool v){Topmost=v;});
        walkShortcut=Toggle(menu,"散步",roaming,delegate(bool v){roaming=v;if(v && inputSync)SetInputSync(false);});
        inputSyncShortcut=Toggle(menu,"键鼠同步",inputSync,SetInputSync);
        AddRoleMenu(menu);
        menu.Items.Add(new Separator());
        Item(menu,"退出",Close);
        Item(menu,"重启",delegate{restart=true;Close();});
        MouseLeftButtonDown+=delegate(object s,MouseButtonEventArgs e){
            grab=e.GetPosition(this);
            origin=PointToScreen(grab);
            dragActor=actors.Find(a=>a.Person.id==clicked);
            if(actors.Count>1 && dragActor==null)return;
            if(dragActor!=null){dragStart=dragActor.Anchor;pressedZone=Hit(dragActor,e);}
            pressed=true;dragging=false;CaptureMouse();
        };
        MouseMove+=delegate(object s,MouseEventArgs e){
            if(!pressed) return;
            Point cursor=PointToScreen(e.GetPosition(this));
            if((cursor-origin).Length>5) dragging=true;
            if(!dragging)return;
            if(pairActivity!=null && pairActivity.Includes(dragActor))
                EndPairActivity();
            if(actors.Count>1 && dragActor!=null){
                dragActor.Chosen=null;
                dragActor.Face=0;
                PlaceActor(dragActor,dragStart+(e.GetPosition(this)-grab));
            }else{
                Point p=PresentationSource.FromVisual(this).CompositionTarget.TransformFromDevice.Transform(cursor);
                Left=p.X-grab.X;Top=p.Y-grab.Y;Clamp();
            }
        };
        MouseLeftButtonUp+=delegate{
            if(!pressed)return;
            bool moved=dragging;
            if(moved && dragActor!=null)dragActor.WalkAfter=DateTime.UtcNow.AddSeconds(3);
            ReleaseMouseCapture();pressed=false;dragActor=null;
            if(!moved)Tap(pressedZone);else{CheckProximity(DateTime.UtcNow);Save();}
            clicked=null;
        };
        LostMouseCapture+=delegate { pressed=false;dragActor=null; };
        Closing+=delegate(object sender,System.ComponentModel.CancelEventArgs e){
            if(!production || exitReady)return;
            e.Cancel=true;
            if(!leaving)Leave();
        };
        if(production)Application.Current.SessionEnding+=delegate{exitReady=true;};
        Closed+=delegate { alarmTick.Stop(); StopWeather(); StopMagic(); StopBell(); if(production)ReleaseTray(); CompositionTarget.Rendering-=OnRendering; CloseModel(); StopVoice(); player.Dispose(); if(!preview && testParty==null)Save(); };
        if(!preview)Loaded+=delegate{
            if(production){StartWelcome();if(testParty==null)StartClock();}
            else if(audition==null)Greet();
            else{
                Title="动作预览 · "+audition;
                ContextMenu.IsEnabled=false;
                PreviewKeyDown+=delegate(object s,KeyEventArgs e){if(e.Key==Key.Escape)Close();};
                SetZoom(1.5);
                if(actors.Count==1)PlaceSingle(new Point(SystemParameters.WorkArea.Right*.62,SystemParameters.WorkArea.Bottom*.46));
                else for(int i=0;i<actors.Count;i++)PlaceActor(actors[i],new Point(Width*.5+(i-.5)*195,Height*.58));
                bubble.Visibility=Visibility.Collapsed;
            }
            CompositionTarget.Rendering+=OnRendering;
        };
    }
    bool Flag(string key,bool fallback){return prefs.ContainsKey(key)?prefs[key]=="1":fallback;}
    double Number(string key,double fallback){double v;return prefs.ContainsKey(key)&&double.TryParse(prefs[key],NumberStyles.Float,CultureInfo.InvariantCulture,out v)&&!double.IsNaN(v)&&!double.IsInfinity(v)?v:fallback;}
    void Clamp(){PlaceSingle(new Point(Left,Top));}
    void PlaceSingle(Point requested){
        // Window.Left/Top may round to device pixels. Keep fractional movement across frames.
        Rect area=SystemParameters.WorkArea;
        singlePosition=new Point(Math.Max(area.Left,Math.Min(requested.X,area.Right-Width)),
                                 Math.Max(area.Top,Math.Min(requested.Y,area.Bottom-Height)));
        Left=singlePosition.X;
        Top=singlePosition.Y;
    }
    void SetZoom(double value,bool persist=true){
        if(changingCast)return;
        changingCast=true;
        try{ResizeCast(value);}
        finally{changingCast=false;}
        SyncPreferences();
        if(persist && !preview && IsVisible)Save();
    }
    void ResizeCast(double value){
        zoom=Math.Max(.5,Math.Min(2.5,value));
        double center=Left+Width/2,bottom=Top+Height;
        LayoutCast();
        if(actors.Count==1){Left=center-Width/2;Top=bottom-Height;Clamp();}
    }
    void Save(){
        if(audition!=null || testingSettings)return;
        StoreGroupPositions();
        try {
            Directory.CreateDirectory(Path.GetDirectoryName(settings));
            var lines=new[]{"clockTone="+toneIndex,"clockLevel="+level,"openMeteoOptIn="+(locate?1:0),"welcomeIndex="+welcomeIndex,"top="+(Topmost?1:0),"walk="+(roaming?1:0),"walkSpeed="+walkSpeed.ToString(CultureInfo.InvariantCulture),"holiday="+(holiday?1:0),"voice="+(sound?1:0),"autoMute="+(autoMute?1:0),"inputSync="+(inputSync?1:0),"party="+party,"zoomV2="+zoom.ToString(CultureInfo.InvariantCulture),"x="+singlePosition.X.ToString(CultureInfo.InvariantCulture),"y="+singlePosition.Y.ToString(CultureInfo.InvariantCulture),"birthdayMonth="+birthdayMonth,"birthdayDay="+birthdayDay,"birthdayGreeting="+lastBirthdayGreeting.ToString("yyyy-MM-dd",CultureInfo.InvariantCulture)}.Concat(prefs.Where(p=>p.Key.StartsWith("actor.",StringComparison.Ordinal)).Select(p=>p.Key+"="+p.Value));
            string tmp=settings+".tmp";
            File.WriteAllLines(tmp,lines);
            if(File.Exists(settings))File.Replace(tmp,settings,null);
            else File.Move(tmp,settings);
        }
        catch(IOException){SaveStatus(false);return;} catch(UnauthorizedAccessException){SaveStatus(false);return;}
        SaveStatus(true);
    }
    static void Item(ItemsControl menu,string label,Action action){MenuItem i=new MenuItem{Header=label}; i.Click+=delegate{action();};menu.Items.Add(i);}
    MenuItem Toggle(ItemsControl menu,string label,bool value,Action<bool> change){MenuItem i=new MenuItem{Header=label,IsCheckable=true,IsChecked=value}; i.Click+=delegate{change(i.IsChecked);SyncPreferences();Save();};menu.Items.Add(i);return i;}
    void Say(string text){message.Text=text;bubble.Visibility=Visibility.Visible;bubbleUntil=DateTime.UtcNow.AddSeconds(5);}
    static bool ValidBirthday(int month,int day){
        return month>=1 && month<=12 && day>=1 && day<=DateTime.DaysInMonth(2000,month);
    }
    bool TryBirthdayGreeting(DateTime date){
        if(date.Month!=birthdayMonth || date.Day!=birthdayDay || date.Date==lastBirthdayGreeting)return false;
        var actor=actors.Find(a=>Array.Exists(a.Person.lines,l=>Array.IndexOf(l.events,"birthday")>=0));
        if(actor==null)return false;
        lastBirthdayGreeting=date.Date;
        Speak(actor,"birthday");
        if(!preview)Save();
        return true;
    }
    void Tick(){
        DateTime now=DateTime.UtcNow;
        double frame=frameClock.Elapsed.TotalSeconds;
        double elapsed=Math.Min(.1,frame-lastFrame);
        lastFrame=frame;
        if(production && !leaving && !inputSync)CheckWelcome(frame);
        if(leaving || opening){
            if(production && !leaving)PollAutoMute(now);
        PollInputSync(elapsed);
        Animate(frame);
            return;
        }
        if(audition!=null){
            if(previewBegan==DateTime.MinValue){
                if(frame<6 && actors.Any(a=>a.Model!=null && a.Model.Bitmap==null)){Animate(frame);return;}
                previewBegan=now;
                if(audition=="walk"){
                    roaming=true;
                    actors[0].WalkDirection=new Vector(-1,0);actors[0].WalkFacing=-1;
                }else if(actors.Count==2){
                    nextPairActivity=audition=="pairSnack"?0:audition=="pairHug"?1:2;
                    StartPairActivity(actors[0],actors[1],now);
                }else BeginMotion(motions[audition],actors[0]);
            }
            double age=(now-previewBegan).TotalSeconds;
            if(audition=="walk" && age>3 && actors[0].WalkDirection.Y==0)
                actors[0].WalkDirection=new Vector(-.8,-.6);
            if(age>(audition=="walk"?6:motions[audition].seconds+.65)){Close();return;}
        }else if(!inputSync){
            TryBirthdayGreeting(now.ToLocalTime().Date);
            AdvanceTeamScene(now);
            CheckProximity(now);
            ScheduleRoaming(now);
        }
        if(production && !leaving)PollAutoMute(now);
        PollInputSync(elapsed);
        Animate(frame);
        if(now>bubbleUntil)bubble.Visibility=Visibility.Collapsed;
        MoveWalkingActors(elapsed);
    }
    int CheckFrames(Application app){
        ShowActivated=false; ShowInTaskbar=false; Topmost=false;
        Left=SystemParameters.VirtualScreenLeft-Width-100;
        var samples=new List<double>();
        double start=-1,previous=0;
        bool tapped=false;
        var timeout=new DispatcherTimer{Interval=TimeSpan.FromSeconds(30)};
        timeout.Tick+=delegate{timeout.Stop();app.Shutdown(1);};
        timeout.Start();
        CompositionTarget.Rendering+=delegate{
            if(lastFrame==previous || actors.Any(a=>a.Model==null || a.Model.Bitmap==null))return;
            if(start<0){start=previous=lastFrame;return;}
            if(lastFrame-previous>.1)Console.WriteLine("gap at {0:F2}s: {1:F0}ms",lastFrame-start,(lastFrame-previous)*1000);
            samples.Add((lastFrame-previous)*1000);
            previous=lastFrame;
            double duration=lastFrame-start;
            if(duration>3)roaming=true;
            if(duration>6 && !tapped){
                tapped=true;clicked=actors[0].Person.id;
                var timer=Stopwatch.StartNew();
                Tap();
                Console.WriteLine("tap_ms={0}",timer.ElapsedMilliseconds);
            }
            if(duration<12)return;
            timeout.Stop();
            samples.Sort();
            Console.WriteLine("ticks={0} rate={1:F1} p95_ms={2:F1} max_ms={3:F1} over100={4}",
                samples.Count,samples.Count/duration,samples[samples.Count*95/100],samples.Last(),samples.Count(d=>d>100));
            app.Shutdown(0);
        };
        return app.Run(this);
    }
    [STAThread] static int Main(string[] args){
        Application app=new Application();
        if(args.Length==1 && args[0]=="--magic-test")return new Pet(false,"illya").CheckMagic(app);
        if(args.Length==1 && args[0]=="--switch-test")return new Pet(false,"illya").CheckSwitch(app);
        if(args.Length==1 && args[0]=="--settings-test")return new Pet(true,"illya").CheckSettings();
        if(args.Length==1 && args[0]=="--bell-test")return new Pet(true,"illya").CheckBells();
        if(args.Length==1 && args[0]=="--clock-test")return new Pet(false,"illya").CheckClock();
        if(args.Length==2 && args[0]=="--desk-shot")return new Pet(false,null).CaptureDeskShot(app,args[1]);
        if(args.Length==1 && args[0]=="--lifecycle-test"){
            var demoPet=new Pet(false,"illya+kuro+miyu");
            return demoPet.CheckLifecycle(app);
        }
        bool test=args.Length==1 && args[0]=="--self-test";
        bool testModel=args.Length>=1 && args[0]=="--model-test";
        bool testTeam=args.Length==1 && args[0]=="--team-model-test";
        bool frames=args.Length==1 && args[0]=="--frame-test";
        bool demo=args.Length==4 && args[0]=="--preview-motion";
        Guid draft;
        if(demo && !Guid.TryParseExact(args[3],"N",out draft))return 1;
        string testParty=testModel?(args.Length==2?args[1]:"illya"):testTeam || frames?"illya+kuro+miyu":null;
        bool interactive=!test && !testModel && !testTeam && !frames && !demo;
        Mutex instanceLock=null;
        if(interactive){
            bool created;
            instanceLock=new Mutex(true,"Local\\CustomDesktopPet-"+productName,out created);
            if(!created){
                instanceLock.Dispose();
                MessageBox.Show(productName+" 桌宠已在运行中，可在系统托盘（右下角）找到它。","自定义桌宠",MessageBoxButton.OK,MessageBoxImage.Information);
                return 0;
            }
        }
        try{
            Pet pet;
            if(demo)testParty=args[1];
            try {pet=new Pet(test,testParty,demo?args[2]:null,demo?args[3]:null);}
            catch(InvalidDataException e){
                if(!test && testParty==null)MessageBox.Show(e.Message,"自定义桌宠");
                return 1;
            }
            if(test)return pet.CheckCast()?0:1;
            if(testModel)return pet.CheckModel(testParty)?0:1;
            if(testTeam)return pet.CheckTeamModels()?0:1;
            if(frames)return pet.CheckFrames(app);
            if(args.Length==1 && args[0]=="--illya")pet.SetParty("illya");
            int result=app.Run(pet);
            if(pet.restart){
                if(instanceLock!=null){try{instanceLock.ReleaseMutex();}catch(ApplicationException){} instanceLock.Dispose(); instanceLock=null;}
                Process.Start(new ProcessStartInfo(Assembly.GetExecutingAssembly().Location){UseShellExecute=true});
            }
            return result;
        }finally{
            if(instanceLock!=null){try{instanceLock.ReleaseMutex();}catch(ApplicationException){} instanceLock.Dispose();}
        }
    }
}
