using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls.Primitives;
using System.Windows.Threading;

internal partial class Pet {
    System.Windows.Forms.NotifyIcon tray;
    System.Drawing.Icon trayImage;
    bool production,opening,leaving,exitReady;
    double openingAt;
    int welcomeIndex;
    readonly DispatcherTimer exitTimer=new DispatcherTimer();
    readonly Dictionary<string,Dictionary<string,VoiceLine>> welcomes=new Dictionary<string,Dictionary<string,VoiceLine>>();

    void LoadWelcomes(){
        string folder=Path.Combine(home,"素材库");
        string index=Path.Combine(folder,"日语原声","开场与告别","lines.json");
        if(!File.Exists(index))return;
        try{
            var data=new JavaScriptSerializer().Deserialize<Dictionary<string,Dictionary<string,VoiceLine>>>(File.ReadAllText(index));
            foreach(var role in data){
                var bank=new Dictionary<string,VoiceLine>();
                foreach(var entry in role.Value){
                    var line=entry.Value;
                    if(line==null || String.IsNullOrWhiteSpace(line.audio) || !(line.seconds>0 && line.seconds<=12))continue;
                    line.LocalAudio=Within(folder,line.audio);
                    if(File.Exists(line.LocalAudio))bank[entry.Key]=line;
                }
                welcomes[role.Key]=bank;
            }
        }catch(Exception e){System.Diagnostics.Trace.WriteLine(e);}
    }

    void InstallTray(){
        try{
            trayImage=System.Drawing.Icon.ExtractAssociatedIcon(System.Reflection.Assembly.GetExecutingAssembly().Location);
            tray=new System.Windows.Forms.NotifyIcon{Icon=trayImage??System.Drawing.SystemIcons.Application,
                Text=productName.Length>55?productName.Substring(0,55):productName,Visible=true};
            tray.MouseClick+=delegate(object sender,System.Windows.Forms.MouseEventArgs e){
                if(leaving)return;
                if(e.Button==System.Windows.Forms.MouseButtons.Left || e.Button==System.Windows.Forms.MouseButtons.Right){
                    Activate();
                    ContextMenu.PlacementTarget=this;
                    ContextMenu.Placement=PlacementMode.MousePoint;
                    ContextMenu.IsOpen=true;
                }
            };
        }catch(Exception e){ShowInTaskbar=true;System.Diagnostics.Trace.WriteLine(e);}
    }
    void ReleaseTray(){
        exitTimer.Stop();
        StopWeather();
        if(tray!=null){tray.Visible=false;tray.Dispose();tray=null;}
        if(trayImage!=null){trayImage.Dispose();trayImage=null;}
    }

    static string Season(DateTime local,bool southern){
        return new[]{"winter","spring","summer","autumn"}[((local.Month%12)/3+(southern?2:0))%4];
    }
    static string TimeGreeting(DateTime local){
        return local.Hour<5 || local.Hour>=23?"late":local.Hour<11?"morning":local.Hour<18?"noon":"evening";
    }
    static string Cue(DateTime local,bool goodbye,bool holidays,Conditions current,int variant){
        string sky=current==null?"":current.Key();
        string period=TimeGreeting(local);
        if(goodbye){
            if(local.Hour>=21 || local.Hour<5)return "bye_night";
            if(sky=="snow" || sky=="cold")return "bye_cold";
            if(sky=="hot" || sky=="rain")return "bye_"+sky;
            return "bye";
        }
        if(holidays && local.Month==1 && local.Day==1)return "newyear";
        if(holidays && local.Month==12 && local.Day==25)return "christmas";
        if(period=="late")return "late";
        if(sky=="rain" || sky=="snow" || sky=="cold" || sky=="hot")return sky;
        if(period=="evening")return period;
        if(period=="morning" && local.DayOfWeek==DayOfWeek.Monday)return "monday";
        if(period=="morning")return period;
        if(sky=="sun")return sky;
        if(local.DayOfWeek==DayOfWeek.Saturday || local.DayOfWeek==DayOfWeek.Sunday)return "weekend";
        return variant%3==2?period:Season(local,current!=null && current.Southern);
    }
    void Wave(double seconds){
        EndPairActivity();
        replies.Clear();
        PetMotion wave;
        if(!motions.TryGetValue("wave",out wave))return;
        var now=DateTime.UtcNow;
        for(int i=0;i<actors.Count;i++){
            var actor=actors[i];
            double delay=i*.13;
            var motion=new PetMotion{id=wave.id,tracks=wave.tracks,seconds=Math.Max(1.65,Math.Min(3.1,seconds-delay))};
            BeginMotion(motion,actor);
            actor.MotionStart=now.AddSeconds(delay);
            actor.Body.Reaction="happy";
            actor.Body.ReactUntil=actor.WalkAfter=now.AddSeconds(seconds+.12);
            actor.Body.SpeechUntil=DateTime.MinValue;
        }
    }
    double Welcome(bool goodbye){
        var local=DateTime.Now;
        Conditions current=locate && weather!=null && weather.Fresh()?weather:null;
        if(!goodbye && TryBirthdayGreeting(local.Date)){Wave(2.6);return 2.6;}
        var actor=actors[welcomeIndex%actors.Count];
        string cue=Cue(local,goodbye,holiday,current,welcomeIndex);
        if(!goodbye)welcomeIndex=(welcomeIndex+1)%30000;
        Dictionary<string,VoiceLine> bank;
        VoiceLine line=null;
        if(welcomes.TryGetValue(actor.Person.id,out bank) && !bank.TryGetValue(cue,out line))
            bank.TryGetValue(goodbye?"bye":TimeGreeting(local),out line);
        double seconds=sound && line!=null?Math.Max(2.25,line.seconds+.25):2.25;
        Wave(seconds);
        if(line!=null)SpeakLine(actor,line,current==null?null:String.Format("{0:0.#}°C",current.temperature_2m));
        else if(!goodbye)Greet();
        else {StopVoice();subtitleActor=actor;PositionSubtitle();Say(actor.Person.name+" · 再见，下次见！");}
        return seconds;
    }
    void StartWelcome(){
        opening=true;
        openingAt=frameClock.Elapsed.TotalSeconds;
        InstallTray();
        RefreshWeather();
    }
    void CheckWelcome(double frame){
        if(locate && weatherRequest==null && DateTime.UtcNow>=nextWeather)RefreshWeather();
        if(!opening)return;
        double age=frame-openingAt;
        if(age<4 && actors.Any(a=>a.Model!=null && a.Model.Bitmap==null))return;
        if(age<2.8 && weatherRequest!=null)return;
        opening=false;
        Welcome(false);
    }
    void Leave(){
        opening=false;
        leaving=true;
        StopBell();
        StopVoice();
        ContextMenu.IsOpen=false;
        ContextMenu.IsEnabled=false;
        IsHitTestVisible=false;
        pressed=false;dragging=false;ReleaseMouseCapture();
        var start=DateTime.UtcNow;
        double seconds=Welcome(true);
        StopWeather();
        exitTimer.Interval=TimeSpan.FromMilliseconds(45);
        exitTimer.Tick+=delegate{
            var now=DateTime.UtcNow;
            var from=voiceStart>start?voiceStart:start;
            if((now-from).TotalSeconds<seconds && (now-start).TotalSeconds<8)return;
            exitTimer.Stop();exitReady=true;Close();
        };
        exitTimer.Start();
    }
    int CheckLifecycle(Application app){
        production=true;
        locate=false;
        ShowActivated=false;
        Left=SystemParameters.VirtualScreenLeft-Width-100;
        bool sawHello=false,sawBye=false;
        var clock=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(60)};
        clock.Tick+=delegate{
            if(frameClock.Elapsed.TotalSeconds>14){clock.Stop();exitReady=true;Close();return;}
            if(!sawHello && !opening && tray!=null && tray.Visible && !ShowInTaskbar &&
               actors.All(a=>a.Motion!=null && a.Motion.id=="wave") && message.Text.Length>0){
                sawHello=true;
                Close();
                sawBye=leaving && actors.All(a=>a.Chosen!=null && a.Chosen.id=="wave") &&
                    welcomes[subtitleActor.Person.id].Any(pair=>pair.Key.StartsWith("bye") && message.Text.Contains(pair.Value.text));
            }
        };
        clock.Start();
        app.Run(this);
        clock.Stop();
        return sawHello && sawBye && tray==null && exitReady && frameClock.Elapsed.TotalSeconds<14?0:1;
    }
    bool CheckGreetings(){
        var day=new DateTime(2026,12,14,14,0,0);
        if(Cue(day,false,true,null,0)!="winter" || Cue(day.AddHours(-6),false,true,null,0)!="monday" ||
           Cue(day.AddDays(11),false,true,null,0)!="christmas" || Cue(day.AddDays(11),false,false,null,0)=="christmas" ||
           Cue(day.AddHours(8),true,true,null,0)!="bye_night" || Season(day,true)!="summer")return false;
        var wet=new JavaScriptSerializer().Deserialize<Forecast>("{\"current\":{\"weather_code\":63,\"temperature_2m\":3,\"is_day\":1,\"time\":1}}").current;
        if(wet.Fresh() || new Conditions{weather_code=71}.Key()!="snow" ||
           new Conditions{weather_code=0,is_day=1,temperature_2m=21}.Key()!="sun" ||
           new Conditions{weather_code=2,temperature_2m=35}.Key()!="hot")return false;
        if(Cue(day,false,true,wet,0)!="rain" || Cue(day,true,true,wet,0)!="bye_rain")return false;
        foreach(var role in cast.Keys){
            Dictionary<string,VoiceLine> bank;
            if(!welcomes.TryGetValue(role,out bank)){
                if(new[]{"illya","kuro","miyu"}.Contains(role))return false;
                continue;
            }
            foreach(var key in "bye bye_night bye_rain bye_cold bye_hot morning noon evening late newyear christmas monday weekend spring summer autumn winter cold hot rain sun snow".Split(' ')){
                if(!bank.ContainsKey(key))return false;
                using(var stream=OpenVoice(bank[key]))if(!Array.Exists(ReadMouth(stream),v=>v>.05))return false;
            }
        }
        return true;
    }
}
