using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;

internal sealed class Package {
    public int schema {get;set;}
    public Character character {get;set;}
    public string portrait {get;set;}
    public string model {get;set;}
}
internal partial class Pet {
    static readonly string home=AppDomain.CurrentDomain.BaseDirectory;
    static readonly string project=Path.GetFullPath(Path.Combine(home,"..",".."));
    static readonly string studio=Path.Combine(project,"工作台","studio");
    static readonly string productName=new DirectoryInfo(home).Name;
    readonly Dictionary<string,Package> packages=new Dictionary<string,Package>();
    readonly Dictionary<string,int> modelRetries=new Dictionary<string,int>();
    readonly Dictionary<string,DateTime> modelRetryAt=new Dictionary<string,DateTime>();
    sealed class LiveModel {
        public Process Process;
        public Task<byte[]> Pending;
        public int PendingSize;
        public byte[] Buffer;
        public WriteableBitmap Bitmap;
    }
    DateTime voiceStart;
    Actor speakingActor;
    float[] mouthFrames=new float[0];

    static string Within(string directory,string file){
        string root=Path.GetFullPath(directory).TrimEnd(Path.DirectorySeparatorChar)+Path.DirectorySeparatorChar;
        string path=Path.GetFullPath(Path.Combine(root,file));
        if(!path.StartsWith(root,StringComparison.OrdinalIgnoreCase))throw new InvalidDataException("Invalid package path");
        return path;
    }

    void LoadPackages(){
        var serializer=new JavaScriptSerializer();
        string folder=Path.Combine(home,"角色包"), manifest=Path.Combine(folder,"active.json");
        if(!File.Exists(manifest))return;
        Dictionary<string,string> enabled;
        try { enabled=serializer.Deserialize<Dictionary<string,string>>(File.ReadAllText(manifest)); }
        catch(Exception e){Trace.WriteLine(e);return;}
        foreach(var entry in enabled){
            try {
                string root=Within(folder,entry.Value);
                var pack=serializer.Deserialize<Package>(File.ReadAllText(Path.Combine(root,"pack.json")));
                if(pack.schema!=1 || pack.character.id!=entry.Key || pack.character.lines.Length==0)continue;
                pack.portrait=Within(root,pack.portrait);
                if(!File.Exists(pack.portrait))continue;
                if(!String.IsNullOrEmpty(pack.model))pack.model=Within(root,pack.model);
                foreach(var line in pack.character.lines){
                    line.LocalAudio=Within(root,line.audio);
                    if(!File.Exists(line.LocalAudio))throw new FileNotFoundException(line.LocalAudio);
                }
                cast[entry.Key]=pack.character;
                packages[entry.Key]=pack;
                if(!pictures.ContainsKey(entry.Key))pictures.Add(entry.Key,new PartyPicture{anchors=new[]{new[]{.5,.5}}});
            }catch(Exception e){Trace.WriteLine(e);}
        }
    }

    void OpenGallery(){OpenPath(Path.Combine(home,"素材库","图库.html"));}
    void OpenStudio(){
        try{
            string app=Path.Combine(project,"万理一空的魔术工坊.exe");
            ProcessStartInfo info=new ProcessStartInfo(app){UseShellExecute=false,CreateNoWindow=true};
            info.EnvironmentVariables["PET_PRODUCT"]=productName;
            Process.Start(info);
        }catch(Exception e){Say("无法打开工坊："+e.Message);}
    }
    void OpenPath(string path){
        try{Process.Start(new ProcessStartInfo(path){UseShellExecute=true});}
        catch(Exception e){Say(e.Message);}
    }
    Stream OpenVoice(VoiceLine line){return line.LocalAudio==null?Asset(line.id+".wav"):File.OpenRead(line.LocalAudio);}

    static float[] ReadMouth(Stream stream){
        var reader=new BinaryReader(stream);
        if(stream.Length<44)return new float[0];
        stream.Position=12;
        while(stream.Position+8<=stream.Length){
            string tag=new string(reader.ReadChars(4));
            uint size=reader.ReadUInt32();
            long stop=Math.Min(stream.Length,stream.Position+size);
            if(tag!="data"){stream.Position=Math.Min(stream.Length,stop+(size%2));continue;}
            var values=new List<float>();
            while(stream.Position+1<stop){
                double energy=0;
                int count=0;
                while(count<2205 && stream.Position+1<stop){double x=reader.ReadInt16()/32768.0;energy+=x*x;count++;}
                values.Add((float)Math.Min(1,Math.Sqrt(energy/count)*5));
            }
            return values.ToArray();
        }
        return new float[0];
    }


    LiveModel StartModel(Package pack){
        if(preview || pack==null || String.IsNullOrEmpty(pack.model))return null;
        string py=Path.Combine(project,".runtime","Scripts","python.exe");
        string worker=Path.Combine(studio,"render_model.py");
        if(!File.Exists(py)||!File.Exists(worker))return null;
        var live=new LiveModel();
        try {
            var info=new ProcessStartInfo(py,"\""+worker+"\" \""+pack.model+"\" \""+motionFile+"\""){
                CreateNoWindow=true,UseShellExecute=false,RedirectStandardInput=true,
                RedirectStandardOutput=true,RedirectStandardError=true,WorkingDirectory=home
            };
            live.Process=Process.Start(info);
            live.Process.ErrorDataReceived+=delegate(object sender,DataReceivedEventArgs e){Trace.WriteLine(e.Data);};
            live.Process.BeginErrorReadLine();
            return live;
        }catch(Exception e){Trace.WriteLine(e);CloseWorker(live);return null;}
    }

    void CloseWorker(LiveModel live){
        if(live==null || live.Process==null)return;
        try{live.Process.StandardInput.Close();if(!live.Process.WaitForExit(80))live.Process.Kill();}
        catch(InvalidOperationException){}
        catch(IOException){}
        live.Process.Dispose();
    }

    void CloseModel(){
        modelRetries.Clear();
        modelRetryAt.Clear();
        foreach(var actor in actors){
            CloseWorker(actor.Model);
            actor.Model=null;
        }
    }

    void AnimateModel(){
        foreach(var actor in actors)UpdateModel(actor);
    }

    void UpdateModel(Actor actor){
        var live=actor.Model;
        string id=actor.Person!=null?actor.Person.id:null;
        if(live==null){
            int retryCount;
            DateTime retryAt;
            if(!preview && id!=null && packages.ContainsKey(id) &&
               modelRetries.TryGetValue(id,out retryCount) && retryCount>0 && retryCount<=3 &&
               modelRetryAt.TryGetValue(id,out retryAt) && DateTime.UtcNow>=retryAt){
                live=actor.Model=StartModel(packages[id]);
                if(live==null){
                    modelRetries[id]=retryCount+1;
                    modelRetryAt[id]=DateTime.UtcNow.AddSeconds(3);
                    return;
                }
            }else return;
        }
        var portrait=actor.Portrait;
        if(live.Pending!=null){
            if(!live.Pending.IsCompleted)return;
            if(live.Pending.Status!=TaskStatus.RanToCompletion){
                Trace.WriteLine(live.Pending.Exception);CloseWorker(live);actor.Model=null;
                if(id!=null){
                    int retryCount;
                    modelRetries.TryGetValue(id,out retryCount);
                    modelRetries[id]=retryCount+1;
                    modelRetryAt[id]=DateTime.UtcNow.AddSeconds(3);
                }
                return;
            }
            if(id!=null){modelRetries.Remove(id);modelRetryAt.Remove(id);}
            int frameSize=live.PendingSize;
            if(live.Bitmap==null || live.Bitmap.PixelWidth!=frameSize)
                live.Bitmap=new WriteableBitmap(frameSize,frameSize,96,96,PixelFormats.Pbgra32,null);
            live.Bitmap.WritePixels(new Int32Rect(0,0,frameSize,frameSize),live.Pending.Result,frameSize*4,0);
            if(actor.PoseOpacity==0 && portrait.Source!=live.Bitmap)
                portrait.Source=live.Bitmap;
            live.Pending=null;
        }
        if(actor.PoseOpacity>=.999 && live.Bitmap!=null)return;
        double x,y;
        if(!TryGetGlobalLook(actor,out x,out y)){
            Vector pointer=Mouse.GetPosition(stage)-actor.Anchor;
            x=2*pointer.X/portrait.Width;y=-2*pointer.Y/portrait.Height;
            if(Math.Abs(x)>2 || Math.Abs(y)>2 || pressed || ContextMenu.IsOpen)x=y=0;
        }
        x=Math.Max(-1,Math.Min(1,x));y=Math.Max(-1,Math.Min(1,y));
        double mouthFrame=(DateTime.UtcNow-voiceStart).TotalSeconds*20;
        float lip=0;
        if(actor==speakingActor && mouthFrame>=0 && mouthFrame<mouthFrames.Length){
            int i=(int)mouthFrame;
            float next=i+1<mouthFrames.Length?mouthFrames[i+1]:0;
            lip=mouthFrames[i]+(next-mouthFrames[i])*(float)(mouthFrame-i);
        }
        string action=actor.Motion!=null?actor.Motion.id:"idle";
        string expression=actor.Body.Expression(DateTime.UtcNow,action);
        double hair=actor.Body.Hair.Value,hem=actor.Body.Hem.Value,lift=actor.Body.Hem.Lift;
        double progress=actor.Progress;
        int sequence=actor.Sequence;
        if(action=="walk"){x=.85*actor.WalkDirection.X;y=-.55*actor.WalkDirection.Y;}
        else if(actor.Face!=0)x=.75*actor.Face;
        long stamp=Stopwatch.GetTimestamp();
        double dt=actor.LookTick==0?.05:(stamp-actor.LookTick)/(double)Stopwatch.Frequency;
        actor.LookTick=stamp;
        actor.Look+=(new Point(x,y)-actor.Look)*(1-Math.Exp(-Math.Min(.15,dt)/.13));
        Point look=actor.Look;
        var dpi=VisualTreeHelper.GetDpi(this);
        int deskFlag=(inputSync && actors.Count==1)?1:0;
        int maxSize=actors.Count==1?896:768;
        int size=deskFlag==1?896:Math.Min(maxSize,Math.Max(384,(int)Math.Ceiling(portrait.Height*dpi.DpiScaleY*1.45/64)*64));
        live.PendingSize=size;
        if(live.Buffer==null || live.Buffer.Length!=size*size*4)
            live.Buffer=new byte[size*size*4];
        var frame=live.Buffer;
        var process=live.Process;
        double sL=inputSync?syncLeftArm:0,sR=inputSync?syncRightArm:0,sNod=inputSync?syncHeadBounce:0,sTilt=inputSync?syncHeadTilt:0;
        live.Pending=Task.Run(delegate{
            process.StandardInput.WriteLine(String.Format(CultureInfo.InvariantCulture,
                "{0} {1} {2} 0 {3} {4} {5} {6} {7} {8} {9} {10} {11} {12} {13} {14} {15}",look.X,look.Y,lip,action,progress,sequence,size,expression,hair,hem,lift,sL,sR,sNod,sTilt,deskFlag));
            process.StandardInput.Flush();
            for(int offset=0;offset<frame.Length;){
                int n=process.StandardOutput.BaseStream.Read(frame,offset,frame.Length-offset);
                if(n==0)throw new EndOfStreamException("Live2D renderer closed");
                offset+=n;
            }
            return frame;
        });
    }
    bool CheckModel(string id){
        try{
            if(party!=id)SetParty(id);
            var live=actors[0].Model; if(live==null)return false;
            SetZoom(.5);
            AnimateModel();
            if(!live.Pending.Wait(TimeSpan.FromSeconds(12)))return false;
            int small=live.PendingSize;
            SetZoom(2.5);
            AnimateModel();
            if(!live.Pending.Wait(TimeSpan.FromSeconds(12)) || live.PendingSize<=small)return false;
            var pixels=live.Pending.Result;
            if(pixels.Length!=live.PendingSize*live.PendingSize*4)return false;
            int visible=0, transparent=0;
            for(int i=3;i<pixels.Length;i+=4){
                if(pixels[i]>200)visible++;
                if(pixels[i]==0)transparent++;
            }
            var line=Array.Find(cast[id].lines,l=>Array.IndexOf(l.events,"custom")>=0)
                     ?? Array.Find(cast[id].lines,l=>Array.IndexOf(l.events,"tap")>=0);
            if(line==null)return false;
            using(var clip=OpenVoice(line)){
                return visible>4000 && transparent>15000 && Array.Exists(ReadMouth(clip),v=>v>.1f);
            }
        }catch(Exception e){Trace.WriteLine(e);return false;}
        finally{CloseModel();}
    }

    bool CheckTeamModels(){
        try{
            if(party!="illya+kuro+miyu")SetParty("illya+kuro+miyu");
            AnimateModel();
            foreach(var actor in actors){
                var live=actor.Model;
                if(live==null || !live.Pending.Wait(TimeSpan.FromSeconds(15)) ||
                   live.Pending.Result.Length!=live.PendingSize*live.PendingSize*4)return false;
            }
            AnimateModel();
            foreach(var actor in actors)
                if(actor.Portrait.Source!=actor.Model.Bitmap)return false;
            return true;
        }catch(Exception e){Trace.WriteLine(e);return false;}
        finally{CloseModel();}
    }
}

