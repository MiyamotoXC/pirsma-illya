using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Globalization;
using System.Reflection;
using System.Media;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Windows.Input;

internal partial class Pet {
    sealed class Reminder {
        public string Note {get;set;}
        public bool Timer {get;set;}
        public int Repeat {get;set;}
        public long Due {get;set;} // UTC for elapsed time, local wall clock for calendar events
        public long Paused {get;set;}
        public long Snooze {get;set;}
        public DateTime Target(){
            if(Snooze>0)return new DateTime(Snooze,DateTimeKind.Utc);
            return new DateTime(Due,Timer?DateTimeKind.Utc:DateTimeKind.Local).ToUniversalTime();
        }
        public bool Ready(DateTime utc){return Paused==0 && Target()<=utc;}
        public void Advance(DateTime local){
            var next=local.Date.Add(new DateTime(Due).TimeOfDay);
            if(next<=local)next=next.AddDays(1);
            Due=WorkingDay(next,Repeat).Ticks;
            Snooze=0;
        }
    }
    static void SnapshotClock(Window w,string name,int scale=2){
        w.UpdateLayout();
        var image=new RenderTargetBitmap((int)w.ActualWidth*scale,(int)w.ActualHeight*scale,96*scale,96*scale,PixelFormats.Pbgra32);
        image.Render(w);
        var enc=new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(image));
        string dir=Path.Combine(Path.GetTempPath(),"IllyaPet-tests");
        Directory.CreateDirectory(dir);
        using(var output=File.Create(Path.Combine(dir,name+".png")))enc.Save(output);
    }
    int CheckClock(){
        clockFile=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N")+".json");
        try{
            int n;
            if(ParseClock("24:00",false,out n) || ParseClock("00:00",true,out n) || ParseClock("25:60",true,out n) ||
              !ParseClock("01：05",true,out n) || n!=65)return 2;
            var friday=new DateTime(2026,12,18,10,0,0);
            var test=new Reminder{Due=friday.Ticks,Repeat=2};
            test.Advance(friday);
            if(test.Due!=friday.AddDays(3).Ticks)return 3;
            ShowActivated=false;Topmost=false;
            Show();
            OpenClock();
            planner.UpdateLayout();
            var calendar=Part<DatePicker>(planner,"date");
            var calendarButton=(Button)calendar.Template.FindName("PART_Button",calendar);
            calendarButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            if(!calendar.IsDropDownOpen)return 13;
            calendar.IsDropDownOpen=false;
            var repeat=Part<ComboBox>(planner,"repeat");
            repeat.IsDropDownOpen=true;
            if(!((System.Windows.Controls.Primitives.Popup)repeat.Template.FindName("PART_Popup",repeat)).IsOpen)return 14;
            repeat.IsDropDownOpen=false;
            Part<TextBox>(planner,"note").Text="带上画册去社团";
            Part<ComboBox>(planner,"repeat").SelectedIndex=1;
            CommitClock();
            if(reminders.Count!=1)return 4;
            Part<Expander>(planner,"bellPanel").IsExpanded=true;
            SnapshotClock(planner,"clock-bells");
            Part<Expander>(planner,"bellPanel").IsExpanded=false;
            SnapshotClock(planner,"clock-alarm");
            Mode(true,null);
            Part<TextBox>(planner,"digits").Text="00:03";
            Part<TextBox>(planner,"note").Text="去阳台浇花";
            CommitClock();
            if(reminders.Count!=2)return 5;
            Action<string> press=delegate(string label){
                var b=Part<StackPanel>(planner,"entries").Children.OfType<DockPanel>().SelectMany(p=>p.Children.OfType<Button>()).First(x=>x.Content.ToString()==label);
                b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            };
            press("暂停");
            LoadClock();ListClock();
            if(reminders[1].Ready(DateTime.UtcNow.AddHours(1)))return 6;
            press("继续");
            if(!reminders[1].Ready(DateTime.UtcNow.AddSeconds(4)))return 7;
            SnapshotClock(planner,"clock-timer");
            planner.Close();
            PollClock(DateTime.UtcNow.AddSeconds(4));
            if(ring==null || activeAlarm!=reminders[1])return 11;
            SnapshotClock(ring,"clock-toast");
            ring.Close();
            if(ring==null || !ring.IsVisible)return 15;
            Part<Button>(ring,"later").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            LoadClock();
            if(reminders[1].Ready(DateTime.UtcNow.AddMinutes(4)) || !reminders[1].Ready(DateTime.UtcNow.AddMinutes(6)))return 8;
            PollClock(DateTime.UtcNow.AddMinutes(6));
            if(ring==null || activeAlarm!=reminders[1])return 12;
            Part<Button>(ring,"done").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            LoadClock();
            if(reminders.Count!=1)return 9;
            Close();
            return 0;
        }catch(Exception ex){Console.WriteLine(ex);return 10;}
        finally{if(File.Exists(clockFile))File.Delete(clockFile);}
    }
    static DateTime WorkingDay(DateTime d,int repeat){
        if(repeat==2)while(d.DayOfWeek==DayOfWeek.Saturday || d.DayOfWeek==DayOfWeek.Sunday)d=d.AddDays(1);
        return d;
    }
    static bool ParseClock(string text,bool timer,out int amount){
        amount=0;
        string[] parts=text.Trim().Replace('：',':').Split(':');
        int a,b;
        if(parts.Length!=2 || !int.TryParse(parts[0],NumberStyles.None,CultureInfo.InvariantCulture,out a) ||
            !int.TryParse(parts[1],NumberStyles.None,CultureInfo.InvariantCulture,out b) || b>59 || a>(timer?999:23))return false;
        amount=a*60+b;
        return !timer || amount>0;
    }
    static string ClockText(long ticks){
        long sec=Math.Max(0,(long)Math.Ceiling(TimeSpan.FromTicks(ticks).TotalSeconds));
        return String.Format("{0:00}:{1:00}",sec/60,sec%60);
    }
    readonly DispatcherTimer alarmTick=new DispatcherTimer{Interval=TimeSpan.FromSeconds(1)};
    List<Reminder> reminders=new List<Reminder>();
    string clockFile;
    Window planner,ring;
    Reminder editing,activeAlarm;
    bool timerMode;
    readonly Dictionary<Reminder,TextBlock> countdowns=new Dictionary<Reminder,TextBlock>();
    static T Part<T>(Window w,string name) where T:class {return (T)w.FindName(name);}
    void StartClock(){
        clockFile=Path.Combine(Path.GetDirectoryName(settings),"reminders.json");
        InitBell();
        try{
            LoadClock();
        }catch(Exception){
            clockFile=null;
            Say("提醒文件读取失败，已保留原文件。");
            return;
        }
        alarmTick.Tick+=delegate{PollClock(DateTime.UtcNow);};
        alarmTick.Start();
    }
    void LoadClock(){
        if(!File.Exists(clockFile))return;
        var data=new JavaScriptSerializer().Deserialize<List<Reminder>>(File.ReadAllText(clockFile));
        if(data==null || data.Any(r=>r==null || r.Note==null || r.Repeat<0 || r.Repeat>2 ||
          r.Due<1 || r.Due>DateTime.MaxValue.Ticks || r.Snooze<0 || r.Snooze>DateTime.MaxValue.Ticks ||
          r.Paused<0 || r.Paused>TimeSpan.FromMinutes(1000).Ticks))throw new InvalidDataException();
        reminders=data;
    }
    bool ChangeClock(Action change){
        var json=new JavaScriptSerializer();
        int edit=reminders.IndexOf(editing),alert=reminders.IndexOf(activeAlarm);
        string backup=json.Serialize(reminders);
        change();
        try{
            Directory.CreateDirectory(Path.GetDirectoryName(clockFile));
            string tmp=clockFile+".tmp";
            File.WriteAllText(tmp,json.Serialize(reminders));
            if(File.Exists(clockFile))File.Replace(tmp,clockFile,null);
            else File.Move(tmp,clockFile);
        }catch(Exception){
            reminders=json.Deserialize<List<Reminder>>(backup);
            editing=edit>=0 && edit<reminders.Count?reminders[edit]:null;
            activeAlarm=alert>=0 && alert<reminders.Count?reminders[alert]:null;
            ListClock();
            MessageBox.Show(ring??planner??this,"无法写入本地提醒文件，修改未保存。请检查磁盘空间及权限。","星光时钟");
            return false;
        }
        ListClock();
        return true;
    }
    Window ClockWindow(bool notice){
        Window w;
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("Clock.xaml"))
            w=(Window)XamlReader.Load(stream);
        w.Owner=this;
        w.ShowActivated=!notice;
        w.Topmost=notice || Topmost;
        w.WindowStartupLocation=WindowStartupLocation.Manual;
        Rect area=SystemParameters.WorkArea;
        Part<ScrollViewer>(w,"body").MaxHeight=Math.Max(150,area.Height-154);
        w.Left=notice?area.Right-w.Width-9:area.Left+(area.Width-w.Width)/2;
        w.Top=notice?area.Bottom-310:area.Top+Math.Max(0,(area.Height-640)/2);
        w.SizeChanged+=delegate{
            if(notice)w.Top=area.Bottom-w.ActualHeight-10;
            else if(w.Top+w.ActualHeight>area.Bottom && w.Top>=area.Top && w.Top<area.Bottom)
                w.Top=area.Bottom-w.ActualHeight;
        };
        SetAppPortrait(Part<ImageBrush>(w,"portrait"));
        Part<Border>(w,"banner").Background=ThemeGradient(new Point(1,.45));
        Part<Border>(w,"banner").MouseLeftButtonDown+=delegate(object s,MouseButtonEventArgs e){
            if(e.LeftButton==MouseButtonState.Pressed)w.DragMove();
        };
        Part<Button>(w,"dismiss").Click+=delegate{w.Close();};
        w.PreviewKeyDown+=delegate(object s,KeyEventArgs e){if(e.Key==Key.Escape)w.Close();};
        return w;
    }
    void PollClock(DateTime utc){
        if(leaving)return;
        if(planner!=null){
            Part<TextBlock>(planner,"subhead").Text=utc.ToLocalTime().ToString("HH:mm:ss")+"  ·  "+productName;
            foreach(var kv in countdowns)kv.Value.Text=When(kv.Key,utc);
        }
        if(opening || ring!=null || (production && frameClock.Elapsed.TotalSeconds<5))return;
        var due=reminders.Where(r=>r.Ready(utc)).OrderBy(r=>r.Target()).FirstOrDefault();
        if(due!=null)Ring(due);
    }
    void Ring(Reminder due){
        activeAlarm=due;
        if(editing==due)Mode(timerMode,null);
        ListClock();
        ring=ClockWindow(true);
        Part<StackPanel>(ring,"editor").Visibility=Visibility.Collapsed;
        Part<StackPanel>(ring,"alert").Visibility=Visibility.Visible;
        Part<TextBlock>(ring,"heading").Text=due.Timer?"计时结束":"约定时间到啦";
        Part<TextBlock>(ring,"subhead").Text=due.Target().ToLocalTime().ToString("M月d日  HH:mm")+"  ·  "+productName;
        Part<TextBlock>(ring,"detail").Text=due.Note;
        bool snooze=false,ack=false;
        Part<Button>(ring,"dismiss").Visibility=Visibility.Collapsed;
        Part<Button>(ring,"later").Click+=delegate{ack=snooze=true;ring.Close();};
        Part<Button>(ring,"done").Click+=delegate{ack=true;ring.Close();};
        ring.Closing+=delegate(object sender,System.ComponentModel.CancelEventArgs e){
            if(leaving || exitReady)return;
            if(!ack){e.Cancel=true;return;}
            if(!ChangeClock(delegate{
                if(snooze)due.Snooze=DateTime.UtcNow.AddMinutes(5).Ticks;
                else if(due.Repeat==0)reminders.Remove(due);
                else due.Advance(DateTime.Now);
            })){e.Cancel=true;ack=snooze=false;due=activeAlarm;}
        };
        ring.Closed+=delegate{StopBell();ring=null;activeAlarm=null;ListClock();};
        ring.Show();
        UpdateBellLabel();
        BeginBell(false,toneIndex);
        if(!dragging && !pressed)Wave(2.4);
        var actor=NextSpeaker();
        if(due.Timer)Speak(actor,"focus_end",due.Note);
        else {subtitleActor=actor;PositionSubtitle();Say(actor.Person.name+" · "+due.Note);}
    }
    static string When(Reminder r,DateTime utc){
        if(r.Snooze!=0)return "稍后提醒  "+r.Target().ToLocalTime().ToString("HH:mm");
        if(r.Timer)return (r.Paused>0?"已暂停  ":"剩余  ")+ClockText(r.Paused>0?r.Paused:r.Due-utc.Ticks);
        return new DateTime(r.Due).ToString("M月d日 HH:mm")+new[]{""," · 每天"," · 周一至五"}[r.Repeat];
    }
    void OpenClock(){
        if(clockFile==null){MessageBox.Show(this,"无法读取本地提醒文件。请检查 reminders.json。","星光时钟");return;}
        if(planner!=null){planner.Activate();return;}
        planner=ClockWindow(false);
        BindBell();
        planner.Closed+=delegate{if(tryingTone)StopBell();planner=null;editing=null;countdowns.Clear();};
        Part<TextBlock>(planner,"subhead").Text=DateTime.Now.ToString("HH:mm:ss")+"  ·  "+productName;
        Part<Button>(planner,"alarmTab").Click+=delegate{if(timerMode)Mode(false,null);};
        Part<Button>(planner,"timerTab").Click+=delegate{if(!timerMode)Mode(true,null);};
        Part<Button>(planner,"cancel").Click+=delegate{Mode(timerMode,null);};
        Part<Button>(planner,"commit").Click+=delegate{CommitClock();};
        var note=Part<TextBox>(planner,"note");
        note.TextChanged+=delegate{Part<TextBlock>(planner,"hint").Visibility=note.Text.Length==0?Visibility.Visible:Visibility.Hidden;};
        var digits=Part<TextBox>(planner,"digits");
        digits.GotKeyboardFocus+=delegate{digits.SelectAll();};
        foreach(int mins in new[]{5,15,25,45}){
            int m=mins;
            var button=new Button{Content=m+" 分",Margin=new Thickness(2,0,2,0),Padding=new Thickness(1),FontSize=13};
            button.Click+=delegate{digits.Text=m.ToString("00")+":00";};
            Part<System.Windows.Controls.Primitives.UniformGrid>(planner,"presets").Children.Add(button);
        }
        Mode(false,null);
        ListClock();
        planner.Show();
        planner.Activate();
    }
    void Mode(bool timer,Reminder row){
        editing=row;timerMode=timer;
        var current=Part<Button>(planner,timer?"timerTab":"alarmTab");
        var other=Part<Button>(planner,timer?"alarmTab":"timerTab");
        current.Background=(Brush)planner.Resources["rose"];current.Foreground=Brushes.White;
        other.ClearValue(Control.BackgroundProperty);other.ClearValue(Control.ForegroundProperty);
        Part<StackPanel>(planner,"calendar").Visibility=timer?Visibility.Collapsed:Visibility.Visible;
        Part<FrameworkElement>(planner,"presets").Visibility=timer?Visibility.Visible:Visibility.Collapsed;
        Part<TextBlock>(planner,"label").Text=timer?"计时事项（选填）":"提醒内容";
        Part<TextBlock>(planner,"hint").Text=timer?"例如，专注学习":"例如，带上画册去社团";
        Part<TextBlock>(planner,"format").Text=timer?"分钟 : 秒":"时 : 分";
        Part<TextBlock>(planner,"choice").Text=timer?"快捷时长":"开始日期与重复";
        Part<TextBox>(planner,"note").Text=row==null?"":row.Note;
        var time=row==null?DateTime.Now.AddMinutes(10):new DateTime(row.Due);
        Part<TextBox>(planner,"digits").Text=timer?"25:00":time.ToString("HH:mm",CultureInfo.InvariantCulture);
        var date=Part<DatePicker>(planner,"date");
        date.DisplayDateStart=DateTime.Today;date.SelectedDate=time.Date<DateTime.Today?DateTime.Today:time.Date;
        Part<ComboBox>(planner,"repeat").SelectedIndex=row==null?0:row.Repeat;
        Part<Button>(planner,"cancel").Visibility=row==null?Visibility.Collapsed:Visibility.Visible;
        Part<Button>(planner,"commit").Content=row!=null?"保存修改":timer?"开始计时":"添加提醒";
        Part<TextBlock>(planner,"status").Text=timer?"最长 999 分 59 秒，可同时开启多个计时。":"按本机时间提醒，使用 24 小时制。";
    }
    void CommitClock(){
        var note=Part<TextBox>(planner,"note").Text.Trim();
        var status=Part<TextBlock>(planner,"status");
        if(!timerMode && note.Length==0){status.Text="请先写下要提醒的事。";return;}
        int value;
        if(!ParseClock(Part<TextBox>(planner,"digits").Text,timerMode,out value)){
            status.Text=timerMode?"请输入有效时长，例如 05:30。":"请输入 00:00 到 23:59 之间的时间。";return;
        }
        var r=new Reminder{Note=note.Length==0?"专注计时":note,Timer=timerMode};
        if(timerMode)r.Due=DateTime.UtcNow.AddSeconds(value).Ticks;
        else{
            var day=Part<DatePicker>(planner,"date").SelectedDate;
            if(!day.HasValue || day.Value.Year>9998){status.Text="请选择有效日期。";return;}
            r.Repeat=Math.Max(0,Part<ComboBox>(planner,"repeat").SelectedIndex);
            var time=WorkingDay(day.Value.Date.AddMinutes(value),r.Repeat);
            if(time<=DateTime.Now && r.Repeat==0){status.Text="这个时间已过，请选择稍后的时间或明天。";return;}
            r.Due=time.Ticks;
            if(time<=DateTime.Now)r.Advance(DateTime.Now);
        }
        if(!ChangeClock(delegate{if(editing!=null)reminders.Remove(editing);reminders.Add(r);}))return;
        Mode(timerMode,null);
        status.Text=timerMode?"计时已开始。":"已安排  "+When(r,DateTime.UtcNow);
        if(timerMode && value==1500 && note.Length==0)Speak(NextSpeaker(),"focus_start","专注计时 · 25 分钟");
    }
    void ListClock(){
        if(planner==null)return;
        var rows=Part<StackPanel>(planner,"entries");
        rows.Children.Clear();countdowns.Clear();
        Part<TextBlock>(planner,"count").Text=reminders.Count+" 项";
        if(reminders.Count==0)rows.Children.Add(new TextBlock{Text="还没有日程，写下第一件想做的事吧。",Margin=new Thickness(0,10,0,10),Foreground=Brushes.SlateGray});
        foreach(var item in reminders.OrderBy(r=>r.Paused>0?DateTime.MaxValue:r.Target())){
            var r=item;
            var panel=new DockPanel{Margin=new Thickness(0,5,0,5)};
            rows.Children.Add(panel);
            Action<string,Action> button=delegate(string caption,Action action){
                var b=new Button{Content=caption,FontSize=12,Margin=new Thickness(5,0,0,0),VerticalAlignment=VerticalAlignment.Center};
                b.Click+=delegate{action();};DockPanel.SetDock(b,Dock.Right);panel.Children.Add(b);
            };
            if(r==activeAlarm)button("查看提醒",delegate{ring.Activate();});
            else{
                button("删除",delegate{
                    if(MessageBox.Show(planner,"删除「"+r.Note+"」？","星光时钟",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)==MessageBoxResult.Yes && r!=activeAlarm){
                        if(ChangeClock(delegate{reminders.Remove(r);}) && editing==r)Mode(false,null);
                    }
                });
                if(r.Timer && r.Snooze==0)button(r.Paused==0?"暂停":"继续",delegate{
                    ChangeClock(delegate{
                        if(r.Paused>0){r.Due=DateTime.UtcNow.Ticks+r.Paused;r.Paused=0;}
                        else r.Paused=Math.Max(1,r.Due-DateTime.UtcNow.Ticks);
                    });
                });
                if(!r.Timer && r.Snooze==0)button("编辑",delegate{Mode(false,r);});
            }
            var info=new StackPanel{ToolTip=r.Note};
            info.Children.Add(new TextBlock{Text=r.Note,TextTrimming=TextTrimming.CharacterEllipsis,FontWeight=FontWeights.SemiBold});
            var when=new TextBlock{Text=When(r,DateTime.UtcNow),FontSize=12,Foreground=Brushes.MediumVioletRed,Margin=new Thickness(0,2,0,0)};
            info.Children.Add(when);panel.Children.Add(info);
            if(r.Timer && r.Paused==0)countdowns[r]=when;
        }
    }
}
