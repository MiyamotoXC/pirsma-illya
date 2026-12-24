using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Media;
using System.Threading.Tasks;
using System.Reflection;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media.Imaging;
using System.Windows.Media;

internal class VoiceLine {
    public string id {get;set;}
    public string text {get;set;}
    public string audio {get;set;}
    public double seconds {get;set;}
    public string[] events {get;set;}
    internal string LocalAudio;
}
internal sealed class Character {
    public string id {get;set;}
    public string name {get;set;}
    public VoiceLine[] lines {get;set;}
}
internal sealed class Catalog { public Character[] characters {get;set;} }
internal sealed class TeamLine : VoiceLine { public string role {get;set;} }

internal sealed class PartyPicture { public double[][] anchors {get;set;} }

internal partial class Pet {
    sealed class Actor {
        public Character Person;
        public Point Anchor;
        public Image Portrait;
        public double Aspect;
        public LiveModel Model;
        public BitmapImage Still;
        public bool WalkingSprite;
        public WalkRig[] Walk;
        public ImageSource PreviousView,TurnFrom;
        public double PreviousMirror,TurnTime;
        public readonly Dynamics Body=new Dynamics();
        public DrawingImage PoseImage;
        public ImageDrawing PoseBase, PoseFirst, PoseSecond;
        public DrawingGroup PoseBackdrop, PoseOverlay, PoseBlend, PosePrimary;
        public ScaleTransform PoseMirror;
        public double PoseOpacity, PoseTime;
        public Point Look;
        public long LookTick;
        public PetMotion Chosen, Motion;
        public DateTime MotionStart, NextActivity, WalkAfter;
        public double Progress;
        public int Sequence, WalkFacing=1;
        public Vector WalkDirection;
        public double WalkPhase;
        public bool Placed;
        public int Face;
        public Image Prop;
        public FrameworkElement HeldBook;
        public FrameworkElement PairBite;
    }
    readonly Image picture=new Image();
    Dictionary<string,PartyPicture> pictures;
    static readonly string[] parties={"illya","kuro","miyu","illya+kuro","illya+miyu","kuro+miyu","illya+kuro+miyu"};
    readonly Canvas stage=new Canvas();
    readonly List<Actor> actors=new List<Actor>();
    readonly Dictionary<string,MenuItem> choices=new Dictionary<string,MenuItem>();
    readonly SoundPlayer player=new SoundPlayer();
    readonly bool preview;
    Dictionary<string,Character> cast;
    string party, clicked;
    int speaker;
    readonly Dictionary<string,int> nextLine=new Dictionary<string,int>();
    readonly Random interactionRandom=new Random();
    Dictionary<string,TeamLine[][]> teamScenes=new Dictionary<string,TeamLine[][]>();
    readonly Queue<TeamLine> replies=new Queue<TeamLine>();
    readonly Dictionary<string,TeamLine[]> lastScene=new Dictionary<string,TeamLine[]>();
    DateTime nextReply;
    Actor subtitleActor;
    static Stream Asset(string key){return Assembly.GetExecutingAssembly().GetManifestResourceStream(key);}
    void LoadCast(string testParty){
        var serializer=new JavaScriptSerializer();
        cast=new Dictionary<string,Character>();
        pictures=new Dictionary<string,PartyPicture>();
        LoadPackages();
        if(cast.Count==0)throw new InvalidDataException("请先在工作台发布角色包。");
        var teamFile=Path.Combine(home,"素材库","日语原声","team.json");
        if(File.Exists(teamFile)){
            var groups=serializer.Deserialize<Dictionary<string,TeamLine[][]>>(File.ReadAllText(teamFile));
            foreach(var group in groups){
                if(!group.Key.Split('+').All(id=>cast.ContainsKey(id)))continue;
                foreach(var line in group.Value.SelectMany(scene=>scene))
                    line.LocalAudio=Within(Path.Combine(home,"素材库"),line.audio);
                teamScenes[group.Key]=group.Value;
            }
        }
        var names=cast.Keys.ToArray();
        for(int i=0;i<names.Length;i++){
            for(int j=i+1;j<names.Length;j++){
                string pair=names[i]+"+"+names[j];
                pictures[pair]=new PartyPicture();
                for(int k=j+1;k<names.Length;k++)pictures[pair+"+"+names[k]]=new PartyPicture();
            }
        }
        LoadMotions();
        if(audition!=null && (!motions.ContainsKey(audition) || !pictures.ContainsKey(testParty) ||
           testParty.Split('+').Length!=(audition.StartsWith("pair")?2:1)))throw new InvalidDataException("预览角色或动作无效");
        picture.PreviewMouseLeftButtonDown+=delegate(object sender,MouseButtonEventArgs e){
            if(actors.Count==1)clicked=actors[0].Person.id;
        };
        stage.Children.Insert(0,picture);
        string saved;
        SetParty(testParty??(prefs.TryGetValue("party",out saved)&&pictures.ContainsKey(saved)?saved:cast.Keys.First()));
        if(actors.Count>1 && inputSync)inputSync=false;
    }
    void AddRoleMenu(ContextMenu menu){
        var root=new MenuItem{Header="切换角色"};menu.Items.Add(root);
        for(int size=1;size<=3;size++){
            if(size>1)root.Items.Add(new Separator());
            foreach(string key in pictures.Keys.Where(p=>p.Split('+').Length==size)){
                string selected=key;
                var names=key.Split('+').Select(id=>cast[id].name);
                var item=new MenuItem{Header=string.Join(" ＋ ",names),IsCheckable=true,IsChecked=key==party};
                root.Items.Add(item);choices.Add(key,item);
                item.Click+=delegate{SelectParty(selected);};
            }
        }
    }
    int voiceVersion;
    void StopVoice(){
        voiceVersion++;
        player.Stop(); var stream=player.Stream;player.Stream=null;if(stream!=null)stream.Dispose();
        mouthFrames=new float[0];
        speakingActor=null;
    }
    void SelectParty(string value){
        if(changingCast || leaving)return;
        if(value!=party){
            bool wasInputSync=inputSync;
            bool toTeam=value!=null && value.IndexOf('+')>=0;
            if(toTeam && wasInputSync)SetInputSync(false);
            SetParty(value);
            if(toTeam && wasInputSync)NotifyInputSyncSingleOnly("组队模式不支持键鼠同步，已自动关闭键鼠同步。");
            Save();
        }
        else choices[value].IsChecked=true;
    }
    bool changingCast;
    void SetParty(string value){
        if(changingCast)return;
        changingCast=true;
        try{ReplaceParty(value);}
        finally{changingCast=false;}
    }
    void ReplaceParty(string value){
        StopMagic();
        pressed=dragging=false;dragActor=null;
        if(IsMouseCaptured)ReleaseMouseCapture();
        EndPairActivity();
        StoreGroupPositions();
        replies.Clear();
        CloseModel();
        StopVoice();
        foreach(var old in actors){
            if(old.Portrait!=picture)stage.Children.Remove(old.Portrait);
            stage.Children.Remove(old.Prop);stage.Children.Remove(old.HeldBook);stage.Children.Remove(old.PairBite);
        }
        closePairs.Clear();lastProximity=DateTime.MinValue;subtitleActor=null;
        actors.Clear();clicked=null;speaker=0;party=value;bubble.Visibility=Visibility.Collapsed;
        foreach(var entry in choices)entry.Value.IsChecked=entry.Key==value;
        bool single=value.IndexOf('+')<0;
        picture.Visibility=single?Visibility.Visible:Visibility.Collapsed;
        foreach(string id in value.Split('+')){
            Package pack;
            packages.TryGetValue(id,out pack);
            var bitmap=new BitmapImage();
            using(var stream=pack==null?Asset("picture."+id):File.OpenRead(pack.portrait)){
                bitmap.BeginInit();bitmap.CacheOption=BitmapCacheOption.OnLoad;
                bitmap.StreamSource=stream;bitmap.EndInit();bitmap.Freeze();
            }
            var portrait=single?picture:new Image();
            portrait.Source=bitmap;
            portrait.SnapsToDevicePixels=true;
            RenderOptions.SetBitmapScalingMode(portrait,BitmapScalingMode.HighQuality);
            var actor=new Actor{Person=cast[id],Portrait=portrait,Still=bitmap,Aspect=(double)bitmap.PixelWidth/bitmap.PixelHeight};
            BitmapImage[] frames;
            if(walkArt.TryGetValue(id,out frames)){
                var candidate=Path.Combine(home,"场景",".preview-"+curveDraft+".rig.json");
                actor.Walk=WalkRig.Load(curveDraft!=null && File.Exists(candidate)?candidate:
                    Within(Path.Combine(home,"场景","走路"),id+".rig.json"),frames);
            }
            actors.Add(actor);
            ChooseWalkDirection(actor);
            actor.Prop=new Image{IsHitTestVisible=false,Visibility=Visibility.Collapsed};
            actor.HeldBook=CreateBook();
            actor.PairBite=new Border{
                Background=new SolidColorBrush(Color.FromRgb(203,139,79)),
                BorderBrush=new SolidColorBrush(Color.FromRgb(117,68,47)),BorderThickness=new Thickness(1),
                CornerRadius=new CornerRadius(10),IsHitTestVisible=false,Visibility=Visibility.Collapsed
            };
            Panel.SetZIndex(actor.PairBite,3);
            RenderOptions.SetBitmapScalingMode(actor.Prop,BitmapScalingMode.HighQuality);
            stage.Children.Add(actor.Prop);stage.Children.Add(actor.HeldBook);stage.Children.Add(actor.PairBite);
            if(!single){
                portrait.RenderTransform=CreatePoseTransform();
                portrait.RenderTransformOrigin=picture.RenderTransformOrigin;
                portrait.PreviewMouseLeftButtonDown+=delegate{clicked=actor.Person.id;};
                stage.Children.Insert(stage.Children.Count-1,portrait);
            }
            actor.Model=StartModel(pack);
            if(actor.Model!=null)actor.Aspect=1;
        }
        LayoutCast();
        UpdatePartyCard();
    }
    void LayoutCast(){
        double syncMul=(inputSync && actors.Count==1)?1.52:1.0;
        double height=(actors.Count==1?174:156)*zoom*syncMul;
        double maxAspect=actors.Sum(a=>a.Aspect);
        Rect area=SystemParameters.WorkArea;
        height=Math.Max(36,Math.Min(height,Math.Min(area.Height-102,(area.Width-8-actors.Count*8)/maxAspect)));
        if(actors.Count>1){
            Left=area.Left;Top=area.Top;Width=area.Width;Height=area.Height;
            double initialStart=area.Width/2-height*actors.Count*.52;
            for(int i=0;i<actors.Count;i++){
                var actor=actors[i];
                actor.Portrait.Height=height;
                actor.Portrait.Width=Math.Round(height*actor.Aspect);
                Point saved;
                if(!actor.Placed)
                    actor.Anchor=ReadActorPoint(actor,out saved)?saved:
                        new Point(initialStart+height*(i+.5)*1.04,area.Height-height/2-24);
                actor.Placed=true;
                PlaceActor(actor,actor.Anchor);
            }
            PositionSubtitle();
            return;
        }
        double left=4;
        foreach(var actor in actors){
            actor.Portrait.Height=height;
            actor.Portrait.Width=Math.Round(height*actor.Aspect);
            Canvas.SetLeft(actor.Portrait,left);Canvas.SetTop(actor.Portrait,84);
            actor.Anchor=new Point(left+actor.Portrait.Width/2,84+height/2);
            left+=actor.Portrait.Width+8;
        }
        Width=Math.Max(212,left-4);Height=height+90;
        if(actors.Count==1){
            Canvas.SetLeft(picture,(Width-picture.Width)/2);
            actors[0].Anchor=new Point(Width/2,84+height/2);
        }
        if(bubble.Visibility==Visibility.Visible)
            Canvas.SetLeft(bubble,Math.Max(4,Math.Min(Width-bubble.Width-4,Canvas.GetLeft(bubble))));
        PlaceSingle(singlePosition);
    }
    Actor NextSpeaker(){var who=actors[speaker];speaker=(speaker+1)%actors.Count;return who;}
    void Speak(Actor actor,string scene,string notice=null,bool random=false){
        if(inputSync && notice==null)return;
        replies.Clear();
        var candidates=actor.Person.lines.Where(l=>l.events.Contains(scene)).ToArray();
        if(candidates.Length==0 && scene=="tap")candidates=actor.Person.lines.Where(l=>l.events.Contains("custom")).ToArray();
        if(candidates.Length==0){StopVoice();Say(notice??"这个角色还没有该场景的台词。");return;}
        string key=actor.Person.id+"."+scene;
        int offset;
        nextLine.TryGetValue(key,out offset);
        int index=offset%candidates.Length;
        if(random && candidates.Length>1)index=(index+interactionRandom.Next(candidates.Length-1))%candidates.Length;
        VoiceLine line=candidates[index];
        nextLine[key]=(index+1)%candidates.Length;
        SpeakLine(actor,line,notice);
    }
    async void SpeakLine(Actor actor,VoiceLine line,string notice=null){
        StopVoice();
        subtitleActor=actor;
        if(!preview && notice==null && actor.Body.ReactUntil>DateTime.UtcNow)
            actor.Body.SpeechUntil=DateTime.UtcNow.AddSeconds(Math.Max(1.3,line.seconds));
        PositionSubtitle();
        Say(actor.Person.name+" · "+line.text+(notice==null?"":"\n"+notice));
        bubbleUntil=DateTime.UtcNow.AddSeconds(Math.Max(5,Math.Max(line.seconds+.5,line.text.Length*.32)));
        if(!sound || preview || ShouldAutoMuteVoice())return;
        int version=voiceVersion;
        try{
            var clip=await Task.Run(delegate{
                using(var source=OpenVoice(line))
                using(var buffer=new MemoryStream()){
                    if(source==null || source.Length<44)throw new InvalidDataException(line.id);
                    source.CopyTo(buffer);
                    buffer.Position=0;
                    var mouth=ReadMouth(buffer);
                    LimitVoice(buffer.GetBuffer(),(int)buffer.Length);
                    return new {Data=buffer.GetBuffer(),Length=(int)buffer.Length,Mouth=mouth};
                }
            });
            if(version!=voiceVersion)return;
            var oldStream=player.Stream;
            player.Stream=new MemoryStream(clip.Data,0,clip.Length,false,true);
            if(oldStream!=null)oldStream.Dispose();
            mouthFrames=clip.Mouth;
            player.Load();player.Play();voiceStart=DateTime.UtcNow;speakingActor=actor;
        }catch(Exception error){
            if(version==voiceVersion)StopVoice();
            System.Diagnostics.Trace.WriteLine(line.id+" "+error);
        }
    }
    void PositionSubtitle(){
        if(subtitleActor==null)return;
        Canvas.SetLeft(bubble,Math.Max(4,Math.Min(Width-bubble.Width-4,subtitleActor.Anchor.X-bubble.Width/2)));
        Canvas.SetTop(bubble,actors.Count==1?8:Math.Max(4,subtitleActor.Anchor.Y-subtitleActor.Portrait.Height/2-79));
    }
    void Tap(Zone zone=Zone.Body){
        if(leaving || inputSync){clicked=null;return;}
        opening=false;
        StopMagic();
        Actor actor=actors.FirstOrDefault(a=>a.Person.id==clicked);
        if(actor!=null){
            if(pairActivity!=null && pairActivity.Includes(actor))EndPairActivity();
            foreach(var a in actors)a.Body.SpeechUntil=DateTime.MinValue;
            if(!StartTeamScene(actor,zone)){
                React(actor,zone);
                Speak(actor,"tap",random:true);
            }
        }
        clicked=null;
    }
    bool StartTeamScene(Actor actor,Zone zone=Zone.Body){
        TeamLine[][] scenes;
        string sceneParty=party;
        var nearby=actors.Where(a=>a!=actor && Near(a,actor,1.12)).ToArray();
        if(nearby.Length==1 && actors.Count==3){
            var partner=nearby[0];
            var pair=actors.Where(a=>a==actor || a==partner).Select(a=>a.Person.id);
            string pairId=string.Join("+",pair);
            if(teamScenes.ContainsKey(pairId))sceneParty=pairId;
        }
        if(!teamScenes.TryGetValue(sceneParty,out scenes))return false;
        string key=sceneParty+"/"+actor.Person.id;
        TeamLine[] last;
        lastScene.TryGetValue(key,out last);
        var available=scenes.Where(s=>s.Length>0 && s[0].role==actor.Person.id).ToList();
        if(available.Count>1)available.Remove(last);
        if(available.Count==0)return false;
        var scene=available[interactionRandom.Next(available.Count)];
        lastScene[key]=scene;
        replies.Clear();
        foreach(var line in scene)replies.Enqueue(line);
        AdvanceTeamScene(DateTime.UtcNow,true,zone);
        return true;
    }
    void AdvanceTeamScene(DateTime now,bool immediately=false,Zone zone=Zone.Body){
        if(inputSync){replies.Clear();return;}
        if(replies.Count==0 || (!immediately && now<nextReply))return;
        var line=replies.Dequeue();
        var actor=actors.Find(a=>a.Person.id==line.role);
        if(actor==null){replies.Clear();return;}
        if(pairActivity!=null && pairActivity.Includes(actor))EndPairActivity();
        if(immediately)React(actor,zone);else PlayRandomMotion(actor);
        if(!preview)actor.Body.SpeechUntil=now.AddSeconds(Math.Max(1.3,line.seconds));
        SpeakLine(actor,line);
        nextReply=now.AddSeconds(Math.Max(1.3,line.seconds)+.32);
    }
    void Greet(){
        DateTime now=DateTime.Now;
        string scene=now.Hour<6 || now.Hour>=23?"goodnight":now.Hour<12?"morning":now.Hour<18?"noon":"evening";
        string notice=null;
        if(holiday && now.Month==1 && now.Day==1)notice="元旦 · 新年快乐";
        if(holiday && now.Month==12 && now.Day==25)notice="圣诞节 · 圣诞快乐";
        Speak(NextSpeaker(),scene,notice);
    }
    void Animate(double time){
        UpdateMotion(time);
        AnimateModel();
    }
    bool CheckCast(){
        foreach(var group in teamScenes.Values)
            foreach(var line in group.SelectMany(scene=>scene))
                using(var audio=OpenVoice(line))if(audio==null || audio.Length<44)return false;
        if(productName!="魔伊"){
            foreach(var actor in cast.Values)
                foreach(var line in actor.lines)
                    using(var audio=OpenVoice(line))if(audio.Length<44)return false;
            return actors.Count>0;
        }
        var labels=ContextMenu.Items.OfType<MenuItem>().Select(item=>(string)item.Header);
        if(!CheckGreetings())return false;
        if(!labels.SequenceEqual(new[]{"静音","设置","星光时钟 · 提醒与计时","置顶","散步","键鼠同步","切换角色","退出","重启"}))return false;
        foreach(string key in parties){
            SetParty(key);stage.Measure(new Size(Width,Height));stage.Arrange(new Rect(0,0,Width,Height));stage.UpdateLayout();
            if(actors[0].Portrait.Height!=(actors.Count==1?174:156))return false;
            foreach(var a in actors){
                clicked=a.Person.id;Tap();
                if(actors.Count>1 && teamScenes.ContainsKey(key)){
                    if(replies.Count==0)return false;
                    while(replies.Count>0){
                        string role=replies.Peek().role;
                        using(var audio=OpenVoice(replies.Peek()))if(audio==null || audio.Length<44)return false;
                        AdvanceTeamScene(DateTime.UtcNow,true);
                        if(!message.Text.StartsWith(cast[role].name+" · "))return false;
                    }
                    continue;
                }
                if(!message.Text.StartsWith(a.Person.name+" · ") || a.Chosen==null || a.Chosen.loop)return false;
                string first=message.Text;
                clicked=a.Person.id;Tap();
                if(a.Person.lines.Count(l=>l.events.Contains("tap"))>1 && message.Text==first)return false;
                foreach(string scene in new[]{"morning","noon","evening","goodnight","focus_start","focus_end","birthday","tap","break","startup"}){Speak(a,scene);if(!a.Person.lines.Any(l=>l.events.Contains(scene)&&message.Text==a.Person.name+" · "+l.text))return false;}
                foreach(var l in a.Person.lines)using(var s=OpenVoice(l))if(s==null || s.Length<44)return false;
                if(a.Person.lines.Select(l=>l.id).Distinct().Count()<20)return false;
            }
            var bmp=new RenderTargetBitmap((int)Width,(int)Height,96,96,PixelFormats.Pbgra32);
            bmp.Render(stage);
            var pixels=new byte[bmp.PixelWidth*bmp.PixelHeight*4];bmp.CopyPixels(pixels,bmp.PixelWidth*4,0);
            int painted=0;
            for(int i=3;i<pixels.Length;i+=4)if(pixels[i]>200)painted++;
            if(painted<3500)return false;
            for(int i=0;i<actors.Count;i++){Greet();if(!message.Text.StartsWith(actors[i].Person.name+" · "))return false;}
        }
        SetParty("illya+kuro+miyu");
        var firstActor=actors[0];var secondActor=actors[1];var thirdActor=actors[2];
        if(!CheckDynamics())return false;
        PlaceActor(firstActor,new Point(260,260));
        PlaceActor(secondActor,new Point(345,260));
        PlaceActor(thirdActor,new Point(550,260));
        Point separate=thirdActor.Anchor;
        CheckProximity(DateTime.UtcNow);
        if(firstActor.Chosen==null || secondActor.Chosen==null || thirdActor.Chosen!=null ||
           replies.Count!=0 || thirdActor.Anchor!=separate)return false;
        var previousMotion=firstActor.Chosen;
        BeginMotion(motions["read"],thirdActor);
        thirdActor.MotionStart=DateTime.UtcNow.AddSeconds(-3);
        UpdateMotion(0);
        if(firstActor.Chosen!=previousMotion || thirdActor.HeldBook.Visibility!=Visibility.Visible)return false;
        if(!CheckRoamingMotion())return false;
        SetParty("illya");
        if(!CheckSingleWalk())return false;
        if(motions.ContainsKey("laundry") && props.ContainsKey("laundry")){
            BeginMotion(motions["laundry"],actors[0]);
            var actor=actors[0];UpdateMotion(0);
            if(actor.Prop.Visibility!=Visibility.Visible || actor.Prop.Source!=props["laundry"])return false;
            actor.Chosen=null;bool previous=roaming;roaming=true;UpdateMotion(0);
            if(walkArt.ContainsKey("illya") && !actor.WalkingSprite)return false;
            roaming=previous;UpdateMotion(0);
        }
        birthdayMonth=2;birthdayDay=29;
        return ValidBirthday(2,29) && !ValidBirthday(2,30)
            && !TryBirthdayGreeting(new DateTime(2028,2,28))
            && TryBirthdayGreeting(new DateTime(2028,2,29))
            && !TryBirthdayGreeting(new DateTime(2028,2,29))
            && TryBirthdayGreeting(new DateTime(2032,2,29));
    }
}
