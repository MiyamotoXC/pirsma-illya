using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Diagnostics;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using System.Threading.Tasks;

internal partial class Pet {
    // Adjust only the playback copy of loud 16-bit PCM lines, after mouth analysis.
    static void LimitVoice(byte[] bytes,int length){
        int pos=12;
        bool pcm=false;
        while(pos+8<=length){
            int id=BitConverter.ToInt32(bytes,pos),size=BitConverter.ToInt32(bytes,pos+4);
            pos+=8;
            if(size<0 || size>length-pos)return;
            if(id==0x20746d66 && size>=16)pcm=BitConverter.ToInt16(bytes,pos)==1 && BitConverter.ToInt16(bytes,pos+14)==16;
            if(id==0x61746164 && pcm && size>=2){
                double sum=0;
                for(int i=pos;i+1<pos+size;i+=2){
                    double sample=BitConverter.ToInt16(bytes,i);
                    sum+=sample*sample;
                }
                double rms=Math.Sqrt(sum/(size/2));
                if(rms<=3900)return;
                for(int i=pos;i+1<pos+size;i+=2){
                    short value=(short)(BitConverter.ToInt16(bytes,i)*3900/rms);
                    bytes[i]=(byte)value;bytes[i+1]=(byte)(value>>8);
                }
                return;
            }
            pos+=size+(size&1);
        }
    }
    int toneIndex,level=95;
    bool tryingTone,importing,testingBell;
    int testLoops;
    int CheckBells(){
        string folder=Path.Combine(Path.GetTempPath(),"bell-"+Guid.NewGuid().ToString("N"));
        clockFile=Path.Combine(folder,"reminders.json");
        testingBell=true;
        InitBell();
        try{
            var a=BellFile(0);
            var b=BellFile(1);
            DecodeBell(b,CustomBell);
            foreach(var path in new[]{a,b,CustomBell}){
                using(var stream=File.OpenRead(path)){
                    var values=ReadMouth(stream);
                    if(values.Length<20 || !values.Any(x=>x>.7))return 1;
                }
            }
            ring=new Window();
            sound=true;
            BeginBell(false,2);
            var frame=new DispatcherFrame();
            var stop=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(100)};
            var watch=Stopwatch.StartNew();
            stop.Tick+=delegate{
                if(testLoops>=2 || watch.Elapsed.TotalSeconds>11 || bell==null)frame.Continue=false;
            };
            stop.Start();
            Dispatcher.PushFrame(frame);
            stop.Stop();
            Console.WriteLine("Muted playback loops: "+testLoops);
            if(testLoops<2 || bell==null || !bell.IsMuted || bell.Source.LocalPath!=CustomBell)return 2;
            StopBell();
            return bell==null?0:3;
        }catch(Exception ex){Console.WriteLine(ex);return 4;}
        finally{
            StopBell();ring=null;sound=false;
            foreach(string file in new[]{"clock-custom.wav","v1-starlight.wav","v1-pulse.wav"}){
                string path=Path.Combine(folder,file);
                if(File.Exists(path))File.Delete(path);
            }
            if(Directory.Exists(folder))Directory.Delete(folder);
        }
    }
    MediaPlayer bell;
    readonly DispatcherTimer previewStop=new DispatcherTimer{Interval=TimeSpan.FromSeconds(10)};
    string BellFolder {get{return Path.GetDirectoryName(clockFile);}}
    string CustomBell {get{return Path.Combine(BellFolder,"clock-custom.wav");}}
    string BellFile(int index){
        if(index==2 && File.Exists(CustomBell))return CustomBell;
        string name=index==1?"pulse.wav":"starlight.wav";
        Directory.CreateDirectory(BellFolder);
        string path=Path.Combine(BellFolder,"v1-"+name);
        using(var source=Assembly.GetExecutingAssembly().GetManifestResourceStream(name)){
            if(!File.Exists(path) || new FileInfo(path).Length!=source.Length)
                using(var output=File.Create(path))source.CopyTo(output);
        }
        return path;
    }
    void InitBell(){
        toneIndex=(int)Math.Max(0,Math.Min(2,Number("clockTone",0)));
        if(toneIndex==2 && !File.Exists(CustomBell))toneIndex=0;
        level=(int)Math.Max(75,Math.Min(100,Number("clockLevel",95)));
        previewStop.Tick+=delegate{if(tryingTone)StopBell();};
    }
    void StopBell(){
        previewStop.Stop();
        tryingTone=false;
        var old=bell;bell=null;
        if(old!=null)old.Close();
        if(planner!=null)Part<Button>(planner,"listen").Content="试听";
    }
    void BeginBell(bool listen,int index){
        StopBell();
        if(!sound || leaving || (listen && ring!=null))return;
        tryingTone=listen;
        if(listen){
            Part<Button>(planner,"listen").Content="停止";
            previewStop.Start();
        }
        var p=bell=new MediaPlayer();
        p.IsMuted=testingBell;
        p.Volume=level/100.0;
        p.MediaEnded+=delegate{
            if(bell!=p)return;
            if(tryingTone || ring==null || !sound || leaving){StopBell();return;}
            if(testingBell)testLoops++;
            p.Position=TimeSpan.Zero;
            p.Play();
        };
        Action failed=delegate{
            if(bell!=p)return;
            StopBell();
            if(!listen && index!=0 && ring!=null){BeginBell(false,0);return;}
            if(listen && planner!=null)Part<TextBlock>(planner,"toneStatus").Text="无法播放，请检查音频设备或重新导入。";
            if(testingBell){Console.WriteLine("playback failed");return;}
            if(ring!=null)Part<TextBlock>(ring,"subhead").Text="铃声播放失败，请检查音频设备";
        };
        p.MediaFailed+=delegate{failed();};
        try{
            p.Open(new Uri(BellFile(index),UriKind.Absolute));
            p.Play();
        }catch(Exception){failed();}
    }
    void SetMute(bool muted){
        sound=!muted;
        if(muted){StopBell();StopVoice();}
        else if(ring!=null)BeginBell(false,toneIndex);
        UpdateBellLabel();
    }
    void UpdateBellLabel(){
        if(planner!=null)Part<TextBlock>(planner,"toneStatus").Text=!sound?"桌宠已静音，解除静音后才会响铃。":
            "铃声 "+level+"%  ·  持续响铃，直到完成或延后";
        if(ring!=null)Part<TextBlock>(ring,"ringInfo").Text=sound?"持续响铃中，完成或延后可停止":"桌宠已静音";
    }
    void BindBell(){
        var combo=Part<ComboBox>(planner,"tones");
        combo.Items.Add("星光魔法铃");
        combo.Items.Add("双音电子闹铃");
        if(File.Exists(CustomBell))combo.Items.Add("自定义铃声");
        combo.SelectedIndex=toneIndex;
        combo.SelectionChanged+=delegate{
            if(combo.SelectedIndex<0)return;
            toneIndex=combo.SelectedIndex;
            if(tryingTone)StopBell();
            if(ring!=null)BeginBell(false,toneIndex);
            Save();
            UpdateBellLabel();
        };
        var volume=Part<Slider>(planner,"level");
        volume.Value=level;
        volume.ValueChanged+=delegate{
            level=(int)volume.Value;
            if(bell!=null)bell.Volume=level/100.0;
            UpdateBellLabel();
        };
        volume.LostMouseCapture+=delegate{Save();};
        volume.LostKeyboardFocus+=delegate{Save();};
        Part<Button>(planner,"listen").Click+=delegate{
            if(tryingTone){StopBell();return;}
            if(ring==null)BeginBell(true,toneIndex);
            UpdateBellLabel();
        };
        Part<Button>(planner,"upload").Click+=delegate{ImportBell();};
        UpdateBellLabel();
    }
    static void DecodeBell(string source,string destination){
        var ffmpeg=Environment.GetEnvironmentVariable("PATH").Split(Path.PathSeparator)
            .Where(dir=>Path.IsPathRooted(dir)).Select(dir=>Path.Combine(dir,"ffmpeg.exe")).FirstOrDefault(File.Exists);
        if(ffmpeg==null)throw new FileNotFoundException("没有找到 FFmpeg，无法导入。");
        string args="-nostdin -v error -protocol_whitelist file -format_whitelist wav,mp3,flac,ogg,mov,aac -i \""+source+
            "\" -map 0:a:0 -t 300 -vn -af \"silenceremove=start_periods=1:start_threshold=-55dB:start_duration=0.03,loudnorm=I=-13:TP=-1.5:LRA=6\" -ac 1 -ar 44100 -c:a pcm_s16le -f wav -n \""+destination+"\"";
        using(var proc=Process.Start(new ProcessStartInfo(ffmpeg,args){UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden})){
            if(!proc.WaitForExit(90000)){proc.Kill();throw new TimeoutException();}
            if(proc.ExitCode!=0)throw new InvalidDataException();
        }
        using(var stream=File.OpenRead(destination)){
            if(stream.Length<44144 || !ReadMouth(stream).Any(x=>x>.10f))throw new InvalidDataException();
        }
    }
    async void ImportBell(){
        if(importing || ring!=null)return;
        var window=planner;
        var dialog=new Microsoft.Win32.OpenFileDialog{Title="导入本地铃声 · 最多使用前 5 分钟",
            Filter="音频|*.wav;*.mp3;*.m4a;*.ogg;*.flac;*.aac",Multiselect=false};
        if(dialog.ShowDialog(window)!=true || ring!=null || leaving)return;
        if(File.Exists(CustomBell) && MessageBox.Show(window,"替换上次导入的铃声？原始音乐文件会保留。","星光时钟",MessageBoxButton.YesNo)!=MessageBoxResult.Yes)return;
        string source=dialog.FileName;
        var status=Part<TextBlock>(window,"toneStatus");
        string temp=Path.Combine(BellFolder,Guid.NewGuid().ToString("N")+".wav");
        importing=true;
        status.Text="正在本地转换音频并调整响度…";
        try{
            Directory.CreateDirectory(BellFolder);
            await Task.Run(()=>DecodeBell(source,temp));
            if(leaving || window!=planner)return;
            if(ring!=null){status.Text="请先处理当前提醒，再重新导入。";return;}
            if(tryingTone)StopBell();
            if(File.Exists(CustomBell))File.Replace(temp,CustomBell,null);
            else File.Move(temp,CustomBell);
            var combo=Part<ComboBox>(window,"tones");
            if(combo.Items.Count==2)combo.Items.Add("自定义铃声");
            combo.SelectedIndex=2;
            status.Text="已导入 · "+Path.GetFileName(source);
        }catch(FileNotFoundException){status.Text="找不到 FFmpeg 或源文件，请检查安装和文件路径。";}
        catch(Exception){status.Text="导入失败，请选择至少半秒且有声音的本地音频。";}
        finally{importing=false;try{if(File.Exists(temp))File.Delete(temp);}catch(IOException){}}
    }
}
