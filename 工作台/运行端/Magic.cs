using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls.Primitives;
using System.Windows.Interop;
using System.Windows.Media;
using System.Web.Script.Serialization;

internal partial class Pet {
    int CheckMagic(Application app){
        testingSettings=true;ShowActivated=false;Topmost=false;
        var timer=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromMilliseconds(100)};
        int step=0,errors=0,frames=0;
        var ids=new[]{"illya","miyu","kuro"};
        var watch=System.Diagnostics.Stopwatch.StartNew();
        timer.Tick+=delegate{
            try{
                if(watch.Elapsed.TotalSeconds>24)throw new Exception("timeout");
                if(step<ids.Length){
                    if(caster==null){
                        if(frames>0){
                            if(frames<6 || magicWindow!=null)throw new Exception("missing effect");
                            step++;frames=0;
                            if(step<ids.Length)SetParty(ids[step]);
                            return;
                        }
                        var actor=actors[0];
                        if(actor.Model!=null && actor.Model.Bitmap==null)return;
                        using(var audio=OpenVoice(magicVoices[actor.Person.id]))
                            if(!Array.Exists(ReadMouth(audio),v=>v>.1f))throw new Exception("empty audio");
                        if(!TryMagic(actor,true))throw new Exception("cast failed");
                    }else if(effect!=null && effect.IsVisible){
                        frames++;
                        if(caster.Model==null || caster.Model.Bitmap==null)throw new Exception("model unavailable");
                        if(effect.Progress>.68 && effect.Progress<.78){
                            int w=(int)effect.ActualWidth,h=(int)effect.ActualHeight;
                            var img=new System.Windows.Media.Imaging.RenderTargetBitmap(w,h,96,96,PixelFormats.Pbgra32);
                            img.Render(effect);
                            byte[] buffer=new byte[w*h*4];img.CopyPixels(buffer,w*4,0);
                            int count=0;
                            for(int i=3;i<buffer.Length;i+=4)if(buffer[i]>40)count++;
                            Console.WriteLine(ids[step]+" effect pixels "+count);
                            if(count<250)throw new Exception("empty frame");
                        }
                    }
                    return;
                }
                SetParty("illya+kuro+miyu");
                roaming=true;nextSpell=DateTime.MaxValue;
                var now=DateTime.UtcNow;
                foreach(var a in actors){a.Motion=motions["walk"];a.MotionStart=now.AddSeconds(-10);a.NextActivity=now.AddSeconds(25);}
                actors[1].MotionStart=now.AddSeconds(-3);
                ScheduleRoaming(now);
                if(actors[0].Chosen==null || actors[2].Chosen==null || actors[1].Chosen!=null)throw new Exception("walk deadline");
                UpdateMotion(frameClock.Elapsed.TotalSeconds);
                if(actors[0].Motion.loop || actors[2].Motion.loop || actors[1].Motion.id!="walk")throw new Exception("no break");
                if(!TryMagic(actors[1],true))throw new Exception("group effect");
                UpdateMotion(frameClock.Elapsed.TotalSeconds);
                if(magicWindow==null || !magicWindow.IsVisible)throw new Exception("group overlay");
                SetParty("illya");
                if(magicWindow!=null || caster!=null)throw new Exception("overlay leaked");
                Console.WriteLine("walk cap, group independence and cancellation passed");
            }catch(Exception ex){Console.WriteLine(ex);errors++;}
            timer.Stop();Close();
        };
        timer.Start();app.Run(this);return errors;
    }
    readonly Dictionary<string,VoiceLine> magicVoices=new Dictionary<string,VoiceLine>();
    readonly Dictionary<string,PetMotion> magicMotions=new Dictionary<string,PetMotion>();
    Actor caster;
    PetMotion spell;
    [DllImport("user32.dll")]
    static extern int GetWindowLong(IntPtr hWnd,int nIndex);
    [DllImport("user32.dll")]
    static extern int SetWindowLong(IntPtr hWnd,int nIndex,int dwNewLong);

    Window magicWindow;
    PrismEffect effect;
    DateTime nextSpell;

    void LoadMagic(){
        var folder=Path.Combine(home,"素材库");
        var index=Path.Combine(folder,"日语原声","星光特技","lines.json");
        var tracks=Path.Combine(home,"场景","spell_motions.json");
        if(!File.Exists(index) || !File.Exists(tracks))return;
        try{
            foreach(var motion in new JavaScriptSerializer().Deserialize<PetMotion[]>(File.ReadAllText(tracks)))
                magicMotions[motion.id]=motion;
            var entries=new JavaScriptSerializer().Deserialize<Dictionary<string,VoiceLine>>(File.ReadAllText(index));
            foreach(var entry in entries){
                var line=entry.Value;
                if(!cast.ContainsKey(entry.Key) || line==null || !(line.seconds>.3 && line.seconds<8))continue;
                line.LocalAudio=Within(folder,line.audio);
                if(File.Exists(line.LocalAudio) && magicMotions.ContainsKey("magic_"+entry.Key))magicVoices[entry.Key]=line;
            }
        }catch(Exception e){System.Diagnostics.Trace.WriteLine(e);}
    }
    bool TryMagic(Actor actor,bool manual){
        VoiceLine line;
        PetMotion gesture;
        if(inputSync || leaving || actor==null || !actors.Contains(actor) || ring!=null ||
            !magicVoices.TryGetValue(actor.Person.id,out line) ||
            !magicMotions.TryGetValue("magic_"+actor.Person.id,out gesture))return false;
        var now=DateTime.UtcNow;
        if(!manual && (caster!=null || now<nextSpell || replies.Count>0 ||
            pairActivity!=null || bubbleUntil>now || actors.Any(a=>a.Body.SpeechUntil>now)))return false;
        if(manual){opening=false;EndPairActivity();replies.Clear();StopMagic();}
        spell=new PetMotion{id=gesture.id,tracks=gesture.tracks,seconds=line.seconds+.82};
        caster=actor;
        BeginMotion(spell,actor);
        actor.Body.Reaction="happy";
        actor.Body.ReactUntil=actor.WalkAfter=now.AddSeconds(spell.seconds);
        actor.NextActivity=DateTime.MinValue;
        nextSpell=now.AddSeconds(18);
        SpeakLine(actor,line);
        return true;
    }
    void StopMagic(){
        if(magicWindow!=null){try{magicWindow.Close();}catch(Exception){}}
        if(caster!=null && caster.Chosen==spell){
            caster.Chosen=null;
            caster.Body.ReactUntil=caster.WalkAfter=DateTime.MinValue;
        }
        magicWindow=null;effect=null;caster=null;spell=null;
    }
    void UpdateMagic(){
        var a=caster;
        if(a==null)return;
        if(a.Chosen!=spell || a.Motion!=spell || leaving || (pressed && dragActor==a)){
            StopMagic();return;
        }
        if(!IsVisible || PresentationSource.FromVisual(stage)==null)return;
        Rect work=SystemParameters.WorkArea;
        Point origin=stage.PointToScreen(new Point());
        origin=PresentationSource.FromVisual(stage).CompositionTarget.TransformFromDevice.Transform(origin);
        double x=origin.X+a.Anchor.X,y=origin.Y+a.Anchor.Y;
        double h=a.Portrait.Height;
        double direction=work.Right-x>=h*2.35 || x<work.Left+work.Width/2?1:-1;
        bool twin=a.Person.id=="kuro";
        double w=Math.Min(work.Width-4,(twin?2:3.1)*h),height=Math.Min(work.Height-4,1.68*h);
        double left=Math.Max(work.Left+1,Math.Min(work.Right-w-1,x-(twin?w/2:direction>0?h*.66:w-h*.66)));
        double top=Math.Max(work.Top+1,Math.Min(work.Bottom-height-1,y-height*.59));
        if(effect==null){
            effect=new PrismEffect(a.Person.id);
            // 使用透明穿透 Window 替代强制置顶的 Popup，严格遵循主窗口 Topmost 置顶状态
            magicWindow=new Window{
                WindowStyle=WindowStyle.None,AllowsTransparency=true,Background=Brushes.Transparent,
                ResizeMode=ResizeMode.NoResize,ShowInTaskbar=false,ShowActivated=false,
                IsHitTestVisible=false,Focusable=false,WindowStartupLocation=WindowStartupLocation.Manual,
                Owner=this,Topmost=Topmost,Content=effect
            };
            magicWindow.SourceInitialized+=delegate{
                IntPtr hwnd=new WindowInteropHelper(magicWindow).Handle;
                if(hwnd!=IntPtr.Zero){
                    const int GWL_EXSTYLE=-20;
                    const int WS_EX_TRANSPARENT=0x20,WS_EX_TOOLWINDOW=0x80,WS_EX_NOACTIVATE=0x08000000;
                    SetWindowLong(hwnd,GWL_EXSTYLE,GetWindowLong(hwnd,GWL_EXSTYLE)|WS_EX_TRANSPARENT|WS_EX_TOOLWINDOW|WS_EX_NOACTIVATE);
                }
            };
        }
        magicWindow.Topmost=Topmost;
        magicWindow.Width=w;magicWindow.Height=height;
        magicWindow.Left=left;magicWindow.Top=top;
        effect.Width=w;effect.Height=height;
        effect.Center=new Point(x-left,y-top+spell.Sample("y",a.Progress,0));
        effect.SizeUnit=h;
        effect.Direction=direction;
        effect.Progress=a.Progress;
        effect.InvalidateVisual();
        if(!magicWindow.IsVisible)magicWindow.Show();
    }

    // One transparent, input-pass-through overlay, sized only to the visible spell.
    sealed class PrismEffect:FrameworkElement {
        public Point Center;
        public double SizeUnit,Direction,Progress;
        readonly bool twin,ice;
        readonly Brush color,gold,halo;
        readonly Pen outline,glint;
        static readonly Geometry Spark=Shape("M0,-1 Q.14,-.13 .68,0 Q.14,.13 0,1 Q-.14,.13 -.68,0 Q-.14,-.13 0,-1Z");
        // Trace the two silhouettes in the supplied 225-unit artwork, once per process.
        static readonly DrawingGroup Black=Projection(true),White=Projection(false);
        static DrawingGroup Projection(bool dark){
            var group=new DrawingGroup();
            Brush ink=Ink(27,20,32),ivory=Ink(255,248,236);
            var outline=new Pen(ink,1.8){LineJoin=PenLineJoin.Round};
            var gilt=new LinearGradientBrush(Ink(128,96,39).Color,Ink(255,239,159).Color,25);
            gilt.GradientStops.Add(new GradientStop(Colors.LemonChiffon,.46));
            var surface=Shape("M36,99 Q50,89 72,87 C89,128 118,166 139,174 L165,213 Q119,203 96,178 C73,152 64,125 36,99 Z");
            using(var d=group.Open()){
                d.DrawGeometry(ink,outline,Shape("M26,48 Q36,46 44,49 Q46,68 61,83 L48,91 Q35,76 26,48Z"));
                d.DrawGeometry(gilt,new Pen(Ink(163,128,67),1),Shape("M24,49 Q22,42 27,38 L40,41 L45,51 Q35,54 24,49Z"));
                d.DrawGeometry(dark?Ink(14,13,23):Ink(240,227,221),null,surface);
                d.PushClip(surface);
                if(dark){
                    var ruby=new Pen(Ink(151,24,48),1.35);
                    var cell=Shape("M-7,0 L-3.5,-6.06 L3.5,-6.06 L7,0 L3.5,6.06 L-3.5,6.06Z");
                    for(int i=0;i<13;i++)for(int j=0;j<12;j++){
                        d.PushTransform(new TranslateTransform(39+i*10.5,87+j*12.12+(i%2)*6.06));
                        d.DrawGeometry(null,ruby,cell);
                        d.Pop();
                    }
                }
                d.DrawGeometry(dark?Ink(67,50,66):ivory,null,Shape("M36,99 Q65,119 91,167 Q114,196 165,213 L85,220 Z"));
                d.DrawGeometry(dark?ivory:ink,null,Shape("M45,97 Q58,82 69,90 L81,135 Z"));
                d.Pop();
                d.DrawGeometry(null,outline,surface);
                d.DrawGeometry(gilt,new Pen(Ink(116,86,42),1.25),Shape("M36,99 Q39,86 56,79 Q68,80 74,87 L70,96 Q60,86 50,101 Q43,96 36,99Z"));
                d.DrawGeometry(dark?ivory:ink,null,Shape("M51,97 Q62,82 69,96 L75,119Z"));
                d.DrawEllipse(ivory,new Pen(ink,1),new Point(58,97),8,8);
                d.DrawGeometry(ink,null,Shape("M58,89 A8,8 0 0 0 58,105 A4,4 0 0 0 58,97 A4,4 0 0 1 58,89Z"));
                d.DrawEllipse(ink,null,new Point(58,93),1.3,1.3);
                d.DrawEllipse(ivory,null,new Point(58,101),1.3,1.3);
            }
            group.Freeze();
            return group;
        }
        static Geometry Shape(string s){var g=Geometry.Parse(s);g.Freeze();return g;}
        static SolidColorBrush Ink(byte r,byte g,byte b){var c=new SolidColorBrush(Color.FromRgb(r,g,b));c.Freeze();return c;}
        public PrismEffect(string id){
            IsHitTestVisible=false;ClipToBounds=true;
            twin=id=="kuro";ice=id=="miyu";
            color=ice?Ink(66,154,255):twin?Ink(230,61,84):Ink(255,94,173);
            gold=ice?Ink(134,251,255):Ink(255,210,97);
            var glow=new RadialGradientBrush(((SolidColorBrush)color).Color,Colors.Transparent);glow.Freeze();halo=glow;
            outline=new Pen(color,1.65);outline.Freeze();
            glint=new Pen(Brushes.White,.92);glint.Freeze();
        }
        static Point Polar(double r,double angle){return new Point(r*Math.Cos(angle),r*Math.Sin(angle));}
        static void Star(DrawingContext d,Point point,double radius,Brush brush){
            d.PushTransform(new TranslateTransform(point.X,point.Y));
            d.PushTransform(new ScaleTransform(radius,radius));
            d.DrawGeometry(brush,null,Spark);
            d.Pop();d.Pop();
        }
        void Seal(DrawingContext d,double r,double turn){
            d.PushTransform(new RotateTransform(turn));
            d.DrawEllipse(null,outline,new Point(),r,r);
            d.DrawEllipse(null,glint,new Point(),r-2,r-2);
            d.DrawEllipse(null,new Pen(gold,1.15),new Point(),r*.78,r*.78);
            int n=ice?6:5;
            for(int i=0;i<n*6;i++){
                double angle=2*Math.PI*i/(n*6);
                d.DrawLine(glint,Polar(r*.85,angle),Polar(r*.94,angle));
                if(i%6!=0)continue;
                d.DrawLine(new Pen(gold,1.05),Polar(r*.76,angle),Polar(r*.76,angle+4*Math.PI/n));
                Star(d,Polar(r,angle),4.8,Brushes.White);
            }
            d.Pop();
        }
        void Project(DrawingContext d,double t){
            double build=Ease(t/.38),cross=Ease((t-.39)/.19),open=Ease((t-.58)/.18);
            for(int sign=-1;sign<=1;sign+=2){
                d.PushTransform(new ScaleTransform(sign,1));
                double px=17+13*build-15*cross+17*open,py=10+6*Math.Cos(t*6);
                d.PushTransform(new TranslateTransform(px,py));
                d.DrawEllipse(halo,null,new Point(10,0),35,23);
                d.PushTransform(new RotateTransform(-65+46*build-111*cross+141*open));
                d.PushTransform(new ScaleTransform(.12+.88*build,.6+.4*build));
                d.PushTransform(new ScaleTransform(.315,.315));
                d.PushTransform(new RotateTransform(-50));
                d.PushTransform(new TranslateTransform(-39,-65));
                d.DrawDrawing(sign<0?Black:White);
                d.Pop();d.Pop();d.Pop();
                Star(d,new Point(61,0),2.8+1.5*Math.Sin(t*19),gold);
                d.Pop();d.Pop();d.Pop();d.Pop();
            }
            double flash=Math.Sin(Math.PI*Ease((t-.48)/.28));
            Star(d,new Point(0,-3),flash*29,Brushes.White);
        }
        void Beam(DrawingContext d,double t){
            double start=ice?.56:.36;
            double build=Ease(t/start),burst=Ease((t-start)/.105),fade=1-Ease((t-.76)/.21);
            d.PushTransform(new ScaleTransform(Direction,1));
            d.PushTransform(new TranslateTransform(35,-9));
            d.PushTransform(new RotateTransform(-12));
            double length=Math.Max(20,Math.Min(185,(Direction>0?Width-Center.X:Center.X)*100/SizeUnit-45));
            double width=(ice?10:13)*burst*fade;
            if(width>.01){
                var end=new Point(length*burst,0);
                for(int i=4;i>0;i--){
                    d.PushOpacity(i==1?1:i==2?.82:.17);
                    d.DrawLine(new Pen(i==1?Brushes.White:i==2?gold:color,width*i){StartLineCap=PenLineCap.Round,EndLineCap=PenLineCap.Round},new Point(),end);
                    d.Pop();
                }
                for(int i=0;i<12;i++){
                    double pos=(i*.163+t*3)%1;
                    double y=(i%2==0?1:-1)*(width*1.15+3*Math.Sin(i+t*26));
                    d.DrawLine(i%3==0?glint:outline,new Point(pos*end.X,y),new Point(Math.Min(end.X,pos*end.X+9),y));
                }
                Star(d,end,12*fade,Brushes.White);
            }
            d.DrawEllipse(halo,null,new Point(),36*build,36*build);
            d.PushTransform(new ScaleTransform(.61,1));
            Seal(d,8+25*build,260*t);
            d.Pop();
            d.DrawEllipse(Brushes.White,null,new Point(),build*6,build*6);
            Star(d,new Point(),build*(10+18*Math.Sin(Math.PI*burst)),Brushes.White);
            d.Pop();d.Pop();d.Pop();
        }
        protected override void OnRender(DrawingContext d){
            double t=Progress,s=SizeUnit/100;
            if(s<=0 || t<=0 || t>=1)return;
            d.PushOpacity(Ease(t/.09)*(1-Ease((t-.80)/.2)));
            d.PushTransform(new TranslateTransform(Center.X,Center.Y));
            d.PushTransform(new ScaleTransform(s,s));
            d.PushTransform(new TranslateTransform(0,43));
            d.PushTransform(new ScaleTransform(1,.24));
            Seal(d,38+5*Ease(t/.3),-95*t);
            d.Pop();d.Pop();
            if(twin)Project(d,t);else Beam(d,t);
            for(int i=0;i<18;i++){
                var v=(t*1.6+i*.38)%1;
                Star(d,new Point((i%2==0?1:-1)*(25+15*Math.Sin(i*3.1+t*5)),41-92*v),
                    (2+i%4)*Math.Sin(v*Math.PI),i%3==0?color:i%3==1?gold:Brushes.White);
            }
            d.Pop();d.Pop();d.Pop();
        }
    }
}
