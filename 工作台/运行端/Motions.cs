using System;
using System.Collections.Generic;
using System.IO;
using System.Globalization;
using System.Windows.Media.Imaging;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Web.Script.Serialization;

internal sealed class PetMotion {
    public string id {get;set;}
    public string label {get;set;}
    public double seconds {get;set;}
    public bool loop {get;set;}
    public Dictionary<string,double[][]> tracks {get;set;}

    static double Tangent(double[][] p,int i){
        if(i==0 || i==p.Length-1)return 0;
        double left=(p[i][1]-p[i-1][1])/(p[i][0]-p[i-1][0]);
        double right=(p[i+1][1]-p[i][1])/(p[i+1][0]-p[i][0]);
        return left*right<=0?0:2*left*right/(left+right);
    }
    public double Sample(string key,double progress,double fallback){
        double[][] points;
        if(!tracks.TryGetValue(key,out points))return fallback;
        for(int i=1;i<points.Length;i++){
            if(progress>points[i][0])continue;
            double p=Math.Max(0,(progress-points[i-1][0])/(points[i][0]-points[i-1][0]));
            double dt=points[i][0]-points[i-1][0];
            return points[i-1][1]+p*p*(3-2*p)*(points[i][1]-points[i-1][1])
                +dt*p*(1-p)*((1-p)*Tangent(points,i-1)-p*Tangent(points,i));
        }
        return points[points.Length-1][1];
    }
}

internal partial class Pet {

    readonly Dictionary<string,PetMotion> motions=new Dictionary<string,PetMotion>();
    readonly Dictionary<string,BitmapImage> props=new Dictionary<string,BitmapImage>();
    readonly Dictionary<string,BitmapImage[]> walkArt=new Dictionary<string,BitmapImage[]>();
    readonly Dictionary<string,BitmapImage> restArt=new Dictionary<string,BitmapImage>();
    readonly HashSet<string> closePairs=new HashSet<string>();
    const double WalkPixelsPerSecond=24;
    static readonly Vector[] walkDirections={
        new Vector(1,0),new Vector(1,1),new Vector(0,1),new Vector(-1,1),
        new Vector(-1,0),new Vector(-1,-1),new Vector(0,-1),new Vector(1,-1)
    };
    DateTime lastProximity;
    Actor dragActor;
    PairActivity pairActivity;
    int nextPairActivity;
    readonly TextBlock teaseHeart=new TextBlock{
        Text="♥",Foreground=Brushes.HotPink,FontWeight=FontWeights.Bold,
        IsHitTestVisible=false,Visibility=Visibility.Collapsed
    };

    sealed class PairActivity {
        public Actor Left, Right, Guest;
        public Point LeftStart, RightStart, GuestStart;
        public DateTime Start;
        public string Kind;
        public double Seconds;
        public bool Includes(Actor actor){return actor!=null && (actor==Left || actor==Right || actor==Guest);}
    }

    static TransformGroup CreatePoseTransform(){
        var transforms=new TransformGroup();
        transforms.Children.Add(new ScaleTransform(1,1));
        transforms.Children.Add(new RotateTransform());
        transforms.Children.Add(new TranslateTransform());
        return transforms;
    }

    BitmapImage SceneImage(params string[] pieces){
        string file=home;
        foreach(var part in pieces)file=Path.Combine(file,part);
        if(!File.Exists(file))return null;
        var image=new BitmapImage();
        image.BeginInit();
        image.CacheOption=BitmapCacheOption.OnLoad;
        image.UriSource=new Uri(file);
        image.EndInit();
        image.Freeze();
        return image;
    }

    string motionFile;
    void LoadMotions(){
        picture.RenderTransform=CreatePoseTransform();
        picture.RenderTransformOrigin=new Point(.5,.65);
        // 魔伊使用完整专属动作表；其余子产物直接调用 工作台/通用模板/basic_motions.json 作为底座
        var sharedBasic=Path.Combine(project,"工作台","通用模板","basic_motions.json");
        var path=(productName!="魔伊" && File.Exists(sharedBasic))?sharedBasic:Path.Combine(studio,"motions.json");
        if(!File.Exists(path))return;
        var serializer=new JavaScriptSerializer();
        motionFile=path;
        var defaults=serializer.Deserialize<PetMotion[]>(File.ReadAllText(path));
        foreach(var motion in defaults)motions[motion.id]=motion;
        // 叠加合并子产物自己的自定义特殊动作（增量覆盖，不重复复制通用模板）
        var custom=Path.Combine(home,"场景",curveDraft==null?"motions.json":".preview-"+curveDraft+".json");
        if(File.Exists(custom)){
            try{
                var overrides=serializer.Deserialize<PetMotion[]>(File.ReadAllText(custom));
                var seen=new HashSet<string>();
                foreach(var motion in overrides){
                    if(string.IsNullOrWhiteSpace(motion.id) || !seen.Add(motion.id) ||
                       !(motion.seconds>=.3 && motion.seconds<=30) || motion.tracks==null)
                        throw new InvalidDataException("Invalid motion");
                    foreach(var points in motion.tracks.Values){
                        if(points.Length<2)throw new InvalidDataException("Empty track");
                        double prev=-1;
                        foreach(var point in points){
                            if(point.Length!=2 || !(point[0]>=0 && point[0]<=1 && point[0]>prev && Math.Abs(point[1])<=100))
                                throw new InvalidDataException("Invalid keyframe");
                            prev=point[0];
                        }
                    }
                }
                foreach(var motion in overrides)motions[motion.id]=motion;
                if(curveDraft!=null)motionFile=custom;
            }catch(Exception ex){System.Diagnostics.Trace.WriteLine(ex);}
        }
        foreach(string id in new[]{"laundry","snack","sleep","read"}){
            var image=SceneImage("场景",id+".png");
            if(image!=null)props[id]=image;
        }
        foreach(string id in cast.Keys){
            var frames=new List<BitmapImage>();
            foreach(string view in new[]{"side-0","side-1","angle-0","angle-1"}){
                var image=SceneImage("场景","走路",id+"-"+view+".png");
                if(image!=null)frames.Add(image);
            }
            if(frames.Count==4)walkArt[id]=frames.ToArray();
            foreach(string pose in new[]{"sit","sideLay","duckSit"}){
                var image=SceneImage("场景","休息",id+"-"+pose+".png");
                if(image!=null)restArt[id+"/"+pose]=image;
            }
        }
        Panel.SetZIndex(bubble,4);
        Panel.SetZIndex(teaseHeart,3);
        stage.Children.Add(teaseHeart);
    }

    string ActorPositionKey(Actor actor){return "actor."+party+"."+actor.Person.id;}
    bool ReadActorPoint(Actor actor,out Point point){
        string value;
        point=new Point();
        if(!prefs.TryGetValue(ActorPositionKey(actor),out value))return false;
        var xy=value.Split(',');
        double x,y;
        if(xy.Length!=2 || !Double.TryParse(xy[0],NumberStyles.Float,CultureInfo.InvariantCulture,out x)
                        || !Double.TryParse(xy[1],NumberStyles.Float,CultureInfo.InvariantCulture,out y)
                        || Double.IsNaN(x) || Double.IsNaN(y) || Double.IsInfinity(x) || Double.IsInfinity(y))return false;
        point=new Point(x*Width,y*Height);
        return true;
    }
    void StoreGroupPositions(){
        if(actors.Count<2 || Width<=0 || Height<=0)return;
        foreach(var actor in actors)
            prefs[ActorPositionKey(actor)]=String.Format(CultureInfo.InvariantCulture,"{0:R},{1:R}",actor.Anchor.X/Width,actor.Anchor.Y/Height);
    }
    void PlaceActor(Actor actor,Point at){
        double half=actor.Portrait.Width/2, vertical=actor.Portrait.Height/2;
        actor.Anchor=new Point(Math.Max(half,Math.Min(Width-half,at.X)),
                               Math.Max(vertical,Math.Min(Height-vertical,at.Y)));
        Canvas.SetLeft(actor.Portrait,actor.Anchor.X-half);
        Canvas.SetTop(actor.Portrait,actor.Anchor.Y-vertical);
        if(actor==subtitleActor)PositionSubtitle();
    }

    void PlayRandomMotion(Actor actor){
        var available=new List<PetMotion>();
        foreach(var motion in motions.Values)
            if(!motion.loop && !motion.id.StartsWith("pair",StringComparison.Ordinal) &&
               (motion.id!="wand" || actor.Person.id!="kuro"))available.Add(motion);
        if(available.Count>1)available.Remove(actor.Chosen);
        if(available.Count>0)BeginMotion(available[interactionRandom.Next(available.Count)],actor);
    }

    void BeginMotion(PetMotion motion,Actor actor){
        actor.Chosen=motion;
        actor.MotionStart=DateTime.UtcNow;
        actor.Sequence++;
        actor.Face=0;
    }

    bool CanRoam(Actor actor){
        return !inputSync && !opening && !leaving && roaming && (!pressed || actors.Count>1 && actor!=dragActor) && !ContextMenu.IsOpen &&
               DateTime.UtcNow>=actor.WalkAfter;
    }

    void ChooseWalkDirection(Actor actor){
        Vector direction=walkDirections[interactionRandom.Next(walkDirections.Length)];
        direction.Normalize();
        actor.WalkDirection=direction;
        if(direction.X!=0)actor.WalkFacing=Math.Sign(direction.X);
    }

    void ScheduleRoaming(DateTime now){
        if(inputSync)return;
        foreach(var actor in actors){
            if(!roaming || actor.Motion==null || actor.Motion.id!="walk" || actor.Chosen!=null){
                actor.NextActivity=DateTime.MinValue;
                continue;
            }
            var limit=actor.MotionStart.AddSeconds(10);
            if(actor.NextActivity==DateTime.MinValue || actor.NextActivity>limit)
                actor.NextActivity=actor.MotionStart.AddMilliseconds(interactionRandom.Next(6000,9901));
            if(now<actor.NextActivity && now<limit)continue;
            actor.NextActivity=DateTime.MinValue;
            ChooseWalkDirection(actor);
            int activity=interactionRandom.Next(100);
            PetMotion rest;
            if((actor.Body.Energy<.28 || activity<17) && motions.TryGetValue("duckSit",out rest)){
                BeginMotion(rest,actor);
                continue;
            }
            if(activity<40 && !actor.Body.Busy(now) && CanRoam(actor) && TryMagic(actor,false))continue;
            PlayRandomMotion(actor);
        }
    }

    bool Near(Actor a,Actor b,double factor){
        double scale=Math.Min(a.Portrait.Height,b.Portrait.Height);
        return (a.Anchor-b.Anchor).Length<=Math.Max(40,scale*factor);
    }

    void CheckProximity(DateTime now){
        if(inputSync || actors.Count<2 || pairActivity!=null || pressed || ContextMenu.IsOpen || replies.Count!=0)return;
        for(int i=0;i<actors.Count;i++){
            for(int j=i+1;j<actors.Count;j++){
                var a=actors[i];var b=actors[j];
                if(a.Body.Busy(now) || b.Body.Busy(now) || a.Chosen!=null || b.Chosen!=null)continue;
                string key=a.Person.id+"+"+b.Person.id;
                if(!Near(a,b,.99)){closePairs.Remove(key);continue;}
                if(!Near(a,b,.77) || closePairs.Contains(key) || (now-lastProximity).TotalSeconds<5)continue;
                if(roaming){
                    if(a.Chosen!=null || b.Chosen!=null || !CanRoam(a) || !CanRoam(b))continue;
                    if(StartPairActivity(a,b,now)){
                        closePairs.Add(key);
                        lastProximity=now;
                        return;
                    }
                }
                PetMotion first, second;
                bool cheerful=interactionRandom.Next(2)==0;
                if(!motions.TryGetValue(cheerful?"wave":"nod",out first) ||
                   !motions.TryGetValue(cheerful?"nod":"cheer",out second))continue;
                closePairs.Add(key);
                lastProximity=now;
                BeginMotion(first,a);BeginMotion(second,b);
                b.MotionStart=now.AddMilliseconds(280);
                a.Face=a.Anchor.X<=b.Anchor.X?1:-1;b.Face=-a.Face;
                a.WalkAfter=b.WalkAfter=now.AddSeconds(3);
            }
        }
    }

    bool StartPairActivity(Actor a,Actor b,DateTime now){
        string[] kinds={"pairSnack","pairHug","pairTease"};
        Actor guest=actors.Find(c=>c!=a && c!=b && c.Chosen==null && !c.Body.Busy(now) && CanRoam(c) && (Near(a,c,.8) || Near(b,c,.8)));
        string kind=guest==null?kinds[nextPairActivity++%kinds.Length]:"pairSnack";
        PetMotion lead, reply;
        if(!motions.TryGetValue(kind,out lead) ||
           !motions.TryGetValue(kind=="pairTease"?"pairSurprise":kind,out reply))return false;
        Actor left=a.Anchor.X<=b.Anchor.X?a:b;
        Actor right=left==a?b:a;
        pairActivity=new PairActivity{Left=left,Right=right,LeftStart=left.Anchor,RightStart=right.Anchor,
                                      Guest=guest,Start=now,Kind=kind,Seconds=lead.seconds};
        BeginMotion(lead,left);BeginMotion(reply,right);
        left.MotionStart=right.MotionStart=now;
        left.Face=1;right.Face=-1;
        left.WalkAfter=right.WalkAfter=now.AddSeconds(lead.seconds+.35);
        left.NextActivity=right.NextActivity=DateTime.MinValue;
        if(guest!=null){
            pairActivity.GuestStart=guest.Anchor;
            BeginMotion(lead,guest);
            guest.MotionStart=now;
            guest.Face=guest.Anchor.X<left.Anchor.X?1:-1;
            guest.WalkAfter=left.WalkAfter;
            guest.NextActivity=left.NextActivity;
        }
        return true;
    }

    void EndPairActivity(){
        if(pairActivity==null)return;
        foreach(var actor in new[]{pairActivity.Left,pairActivity.Right,pairActivity.Guest}){
            if(actor==null)continue;
            actor.WalkDirection=actor==pairActivity.Guest?new Vector(0,-1):
                                new Vector(actor==pairActivity.Left?-1:1,0);
            if(actor.WalkDirection.X!=0)actor.WalkFacing=Math.Sign(actor.WalkDirection.X);
            actor.Chosen=null;
            actor.Face=0;
            actor.Prop.Visibility=Visibility.Collapsed;
            actor.PairBite.Visibility=Visibility.Collapsed;
        }
        teaseHeart.Visibility=Visibility.Collapsed;
        pairActivity=null;
    }

    void UpdatePairActivity(DateTime now){
        var pair=pairActivity;
        if(pair==null)return;
        double phase=(now-pair.Start).TotalSeconds/pair.Seconds;
        if(phase>=1){EndPairActivity();return;}
        double blend=Ease(Math.Min(phase/.24,(1-phase)/.22));
        double gap=Math.Min(pair.Left.Portrait.Height,pair.Right.Portrait.Height);
        gap*=pair.Kind=="pairSnack"?.60:pair.Kind=="pairHug"?.36:.46;
        Point center=pair.LeftStart+(pair.RightStart-pair.LeftStart)*.5;
        PlaceActor(pair.Left,pair.LeftStart+(new Point(center.X-gap/2,center.Y)-pair.LeftStart)*blend);
        PlaceActor(pair.Right,pair.RightStart+(new Point(center.X+gap/2,center.Y)-pair.RightStart)*blend);
        if(pair.Guest!=null){
            double side=pair.GuestStart.X<center.X?-1:1;
            Point seat=new Point(center.X+side*gap*1.45,center.Y);
            PlaceActor(pair.Guest,pair.GuestStart+(seat-pair.GuestStart)*blend);
        }
        if(pair.Kind=="pairTease" && phase>.43 && phase<.71){
            teaseHeart.FontSize=pair.Left.Portrait.Height*.11;
            teaseHeart.Opacity=Ease(Math.Min((phase-.43)/.06,(.71-phase)/.09));
            Canvas.SetLeft(teaseHeart,center.X-teaseHeart.FontSize*.45);
            Canvas.SetTop(teaseHeart,center.Y-pair.Left.Portrait.Height*(.18+phase*.13));
            teaseHeart.Visibility=Visibility.Visible;
        }else teaseHeart.Visibility=Visibility.Collapsed;
    }

    double WalkPeriod(Actor actor){
        double speed=Math.Sqrt(walkSpeed);
        if(actor.Walk==null)return actor.Motion.seconds/speed;
        // At normal scale, one complete cycle travels about 18% of body height.
        double period=Math.Max(.74,Math.Min(1.4,actor.Portrait.Height*.18/WalkPixelsPerSecond))*actor.Motion.seconds/(.85*speed);
        return Math.Min(period,244*actor.Portrait.Height/(768*WalkPixelsPerSecond*walkSpeed));
    }
    void MoveWalkingActors(double elapsed){
        foreach(var actor in actors){
            if(actor.Motion==null || actor.Motion.id!="walk")continue;
            Vector delta=actor.WalkDirection*(WalkPixelsPerSecond*walkSpeed*elapsed);
            actor.WalkPhase=(actor.WalkPhase+elapsed/WalkPeriod(actor))%1;
            Point requested, reached;
            if(actors.Count==1){
                requested=singlePosition+delta;
                PlaceSingle(requested);
                reached=singlePosition;
            }else{
                requested=actor.Anchor+delta;
                PlaceActor(actor,requested);
                reached=actor.Anchor;
            }
            Vector direction=actor.WalkDirection;
            if((requested.X-reached.X)*direction.X>0)direction.X=-direction.X;
            if((requested.Y-reached.Y)*direction.Y>0)direction.Y=-direction.Y;
            actor.WalkDirection=direction;
            if(direction.X!=0)actor.WalkFacing=Math.Sign(direction.X);
        }
    }

    bool CheckSingleWalk(){
        var actor=actors[0];
        var area=SystemParameters.WorkArea;
        var center=new Point(area.Left+(area.Width-Width)/2,area.Top+(area.Height-Height)/2);
        actor.Motion=motions["walk"];
        foreach(var direction in walkDirections){
            PlaceSingle(center);
            Vector unit=direction;
            unit.Normalize();
            actor.WalkDirection=unit;
            for(int i=0;i<60;i++){
                MoveWalkingActors(1.0/60);
                if(actor.WalkDirection!=unit)return false;
                // Simulate Windows reporting rounded positions at 175% scaling.
                Left=Math.Round(Left*1.75)/1.75;
                Top=Math.Round(Top*1.75)/1.75;
            }
            if((singlePosition-center-unit*(WalkPixelsPerSecond*walkSpeed)).Length>.001)return false;
        }
        PlaceSingle(new Point(area.Right-Width,center.Y));
        actor.WalkDirection=new Vector(1,0);
        for(int i=0;i<60;i++){
            MoveWalkingActors(1.0/60);
            if(actor.WalkFacing!=-1)return false;
        }
        actor.Motion=null;
        return true;
    }

    bool CheckRoamingMotion(){
        SetParty("illya+kuro+miyu");
        var a=actors[0];var b=actors[1];var c=actors[2];
        var center=new Point(Width/2,Height/2);
        var walk=motions["walk"];
        double previous=walkSpeed;
        walkSpeed=1;
        a.Motion=walk;
        Point third=c.Anchor;
        foreach(var direction in walkDirections){
            PlaceActor(a,center);
            Vector expected=direction;
            expected.Normalize();
            a.WalkDirection=expected;
            MoveWalkingActors(.1);
            if((a.Anchor-center-expected*(WalkPixelsPerSecond*.1)).Length>.01 || c.Anchor!=third)return false;
        }
        a.WalkDirection=new Vector(0,-1);
        PlaceActor(a,center);
        walkSpeed=2;
        MoveWalkingActors(.1);
        if(Math.Abs((center-a.Anchor).Y-WalkPixelsPerSecond*.2)>.01)return false;
        PlaceActor(a,new Point(center.X,a.Portrait.Height/2));
        MoveWalkingActors(.1);
        if(a.WalkDirection.Y!=1)return false;
        walkSpeed=previous;
        bool previouslyRoaming=roaming;
        roaming=true;
        PlaceActor(a,center-new Vector(40,0));
        PlaceActor(b,center+new Vector(40,0));
        PlaceActor(c,new Point(center.X,Height-20));
        nextPairActivity=0;
        DateTime now=DateTime.UtcNow;
        CheckProximity(now);
        if(pairActivity==null || pairActivity.Kind!="pairSnack" || pairActivity.Guest!=null)return false;
        if(a.Chosen!=motions["pairSnack"] || b.Chosen!=a.Chosen || c.Chosen!=null)return false;
        UpdatePairActivity(now.AddSeconds(pairActivity.Seconds*.5));
        if(Math.Abs(a.Anchor.Y-b.Anchor.Y)>.01)return false;
        UpdatePairActivity(now.AddSeconds(10));
        if(pairActivity!=null || a.Chosen!=null || b.Chosen!=null || a.WalkDirection.X!=-1 || b.WalkDirection.X!=1)return false;
        if(!StartPairActivity(a,b,now) || pairActivity.Kind!="pairHug" || a.Chosen!=b.Chosen)return false;
        EndPairActivity();
        if(!StartPairActivity(a,b,now) || pairActivity.Kind!="pairTease" || b.Chosen.id!="pairSurprise")return false;
        UpdatePairActivity(now.AddSeconds(2.2));
        if(teaseHeart.Visibility!=Visibility.Visible)return false;
        EndPairActivity();
        if(!restArt.ContainsKey(c.Person.id+"/duckSit"))return false;
        c.Motion=motions["duckSit"];
        c.Progress=.5;
        ApplyPose(c,1);
        if(c.PoseOpacity<=0 || c.Portrait.Source!=c.PoseImage)return false;
        roaming=previouslyRoaming;
        return true;
    }

    void UpdateMotion(double seconds){
        var now=DateTime.UtcNow;
        UpdatePairActivity(now);
        foreach(var actor in actors){
            if(actor.Chosen!=null && (now-actor.MotionStart).TotalSeconds>=actor.Chosen.seconds && actor.Motion==actor.Chosen){
                actor.Chosen=null;
                actor.Face=0;
            }
            var next=Resolve(actor,now);
            if(next!=actor.Motion){
                actor.Motion=next;
                if(next==null || next!=actor.Chosen)actor.MotionStart=now;
                actor.Sequence++;
            }
            double elapsed=Math.Max(0,(now-actor.MotionStart).TotalSeconds);
            actor.Progress=next==null?0:next.id=="walk"?actor.WalkPhase:
                           next.loop?(elapsed/next.seconds)%1:Math.Min(1,elapsed/next.seconds);
            ApplyPose(actor,seconds);
            UpdateProp(actor);
        }
        UpdateMagic();
    }

    void ApplyPose(Actor actor,double seconds){
        var motion=actor.Motion;
        double phase=actor.Progress;
        var transforms=(TransformGroup)actor.Portrait.RenderTransform;
        var scale=(ScaleTransform)transforms.Children[0];
        var rotation=(RotateTransform)transforms.Children[1];
        var translate=(TranslateTransform)transforms.Children[2];
        bool walking=motion!=null && motion.id=="walk";
        double dt=Math.Max(0,Math.Min(.1,seconds-actor.PoseTime));
        actor.PoseTime=seconds;
        double lean=actor.Body.Spring(walking?1.25*Math.Sin(phase*2*Math.PI):0,dt);
        double drive=walking?lean*.52:actor.Look.X*.45+rotation.Angle*.065;
        if(motion!=null)drive+=motion.Sample("body",phase,0)*.05+motion.Sample("yaw",phase,0)*.02;
        actor.Body.Simulate(actors.Count==1?singlePosition:actor.Anchor,dt,drive,
                            walking?Math.Cos(phase*4*Math.PI):translate.Y/24);
        BitmapImage[] frames;
        ImageSource first=null,second=null;
        double mix=0,mirror=1,cover=0;
        if(walking && walkArt.TryGetValue(actor.Person.id,out frames)){
            int view=actor.WalkDirection.Y==0?0:2;
            first=frames[view];second=frames[view+1];
            mix=(1-Math.Cos(phase*2*Math.PI))/2;
            if(actor.Walk!=null){
                var rigView=actor.Walk[view/2];
                double travel=WalkPixelsPerSecond*walkSpeed*WalkPeriod(actor)*768/actor.Portrait.Height;
                rigView.Step(phase,travel*Math.Max(.6,Math.Abs(actor.WalkDirection.X)),lean);
                rigView.Drape(actor.Body.Hair.Value,actor.Body.Hem.Value,actor.Body.Hem.Lift);
                first=rigView.Image;second=null;mix=0;
                int facingSign=actor.WalkFacing;
                if(actor.PreviousView!=null && (actor.PreviousView!=first || actor.PreviousMirror!=facingSign)){
                    var old=new DrawingGroup{
                        Transform=new ScaleTransform(actor.PreviousMirror*facingSign,1,384,384),
                        Children={new ImageDrawing(actor.PreviousView,new Rect(0,0,768,768))}
                    };
                    actor.TurnFrom=new DrawingImage(old).CloneCurrentValue();
                    actor.TurnFrom.Freeze();
                    actor.TurnTime=seconds;
                }
                if(actor.TurnFrom!=null){
                    mix=1-Ease((seconds-actor.TurnTime)/.16);
                    if(mix>0)second=actor.TurnFrom;
                    else actor.TurnFrom=null;
                }
                actor.PreviousView=first;
                actor.PreviousMirror=facingSign;
            }
            mirror=actor.WalkFacing;
            cover=1;
        } else if(motion!=null){
            string pose=motion.id=="sleep"?"sideLay":motion.id=="pairSnack"?"sit":motion.id;
            BitmapImage rest;
            if(restArt.TryGetValue(actor.Person.id+"/"+pose,out rest)){
                first=rest;
                cover=Ease(Math.Min((phase-.15)/.18,(.88-phase)/.16));
                if(motion.id=="pairSnack" && actor.Face<0)mirror=-1;
            }
        }
        if(!walking){actor.PreviousView=null;actor.TurnFrom=null;}
        actor.WalkingSprite=first!=null && cover>0;
        double slew=1-Math.Exp(-dt/.065);
        ShowPose(actor,first,second,mix,mirror,cover,slew);
        bool rig=actor.Model!=null && (motion!=null && (motion.id=="nod" || motion.id=="bow"));
        double scaleX=motion==null?1:motion.Sample("sx",phase,1);
        double scaleY=motion==null || rig?1:motion.Sample("sy",phase,1);
        double seatedBreath=cover*.006*Math.Sin(seconds*2.1+actor.Anchor.X*.06);
        double facing=actor.Face==0?1:actor.Face;
        double angle=motion==null?0:facing*motion.Sample("tilt",phase,0);
        double y=motion==null || rig?0:motion.Sample("y",phase,0);
        if(inputSync && motion==null && actor.Model==null){
            angle+=syncHeadTilt*2.8;
            y+=syncHeadBounce*3.2;
        }
        scale.ScaleX+=(scaleX-scale.ScaleX)*slew;
        scale.ScaleY+=(1+(scaleY-1)*(1-cover)+seatedBreath-scale.ScaleY)*slew;
        rotation.Angle+=(angle*(1-cover)-rotation.Angle)*slew;
        translate.Y+=(y*(walking?1:1-cover)-translate.Y)*slew;
        if(walking && actor.Walk!=null){
            translate.Y=-WalkRig.Rise(phase)*actor.Portrait.Height/768;
        }
    }

    static double Ease(double value){
        double t=Math.Max(0,Math.Min(1,value));
        return t*t*(3-2*t);
    }

    void ShowPose(Actor actor,ImageSource first,ImageSource second,double mix,double mirror,double cover,double slew){
        ImageSource live=actor.Model==null?null:actor.Model.Bitmap;
        ImageSource ordinary=live??actor.Still;
        actor.PoseOpacity+=(cover-actor.PoseOpacity)*slew;
        if(cover==0 && actor.PoseOpacity<.01){
            actor.PoseOpacity=0;
            actor.Portrait.Source=ordinary;
            return;
        }
        if(actor.PoseImage==null){
            var bounds=new Rect(0,0,768,768);
            actor.PoseBase=new ImageDrawing(ordinary,bounds);
            actor.PoseFirst=new ImageDrawing(first,bounds);
            actor.PoseSecond=new ImageDrawing(second,bounds);
            actor.PoseBackdrop=new DrawingGroup{Children={actor.PoseBase}};
            actor.PosePrimary=new DrawingGroup{Children={actor.PoseFirst}};
            actor.PoseBlend=new DrawingGroup{Children={actor.PoseSecond}};
            actor.PoseMirror=new ScaleTransform(1,1,384,384);
            actor.PoseOverlay=new DrawingGroup{Transform=actor.PoseMirror,Children={actor.PosePrimary,actor.PoseBlend}};
            actor.PoseImage=new DrawingImage(new DrawingGroup{Children={actor.PoseBackdrop,actor.PoseOverlay}});
        }
        if(cover>0){
            actor.PoseFirst.ImageSource=first;
            actor.PoseSecond.ImageSource=second;
            actor.PosePrimary.Opacity=1-Math.Pow(mix,4);
            actor.PoseBlend.Opacity=mix;
            actor.PoseMirror.ScaleX=mirror;
        }
        actor.PoseBase.ImageSource=ordinary;
        actor.PoseBackdrop.Opacity=1-Math.Pow(actor.PoseOpacity,3);
        actor.PoseOverlay.Opacity=actor.PoseOpacity;
        actor.Portrait.Source=actor.PoseImage;
    }
    static FrameworkElement CreateBook(){
        var canvas=new Canvas{Width=60,Height=38,IsHitTestVisible=false,Visibility=Visibility.Collapsed};
        for(int i=0;i<2;i++){
            var page=new Border{Width=29,Height=35,CornerRadius=new CornerRadius(3),
                Background=new SolidColorBrush(Color.FromRgb(255,229,192)),
                BorderBrush=new SolidColorBrush(Color.FromRgb(129,70,103)),BorderThickness=new Thickness(2)};
            Canvas.SetLeft(page,i*30);canvas.Children.Add(page);
            var strokes=new StackPanel{Margin=new Thickness(4,7,4,5)};
            for(int line=0;line<3;line++)strokes.Children.Add(new Border{Height=1,Margin=new Thickness(0,0,0,4),Background=Brushes.Tan});
            page.Child=strokes;
            page.RenderTransformOrigin=new Point(i==0?1:0,.5);
            page.RenderTransform=new ScaleTransform(1,1);
        }
        return canvas;
    }

    void UpdateProp(Actor actor){
        var item=actor.Prop;
        var action=actor.Chosen;
        double phase=actor.Progress;
        actor.HeldBook.Visibility=Visibility.Collapsed;
        actor.PairBite.Visibility=Visibility.Collapsed;
        if(pairActivity!=null && pairActivity.Kind=="pairSnack" && pairActivity.Includes(actor)){
            BitmapImage snack;
            if(actor==pairActivity.Left && props.TryGetValue("snack",out snack) && phase>.27 && phase<.82){
                var other=pairActivity.Right;
                item.Source=snack;
                item.Width=actor.Portrait.Height*.43;item.Height=actor.Portrait.Height*.31;
                Canvas.SetLeft(item,(actor.Anchor.X+other.Anchor.X-item.Width)/2);
                Canvas.SetTop(item,(actor.Anchor.Y+other.Anchor.Y)/2+actor.Portrait.Height*.45-item.Height);
                Panel.SetZIndex(item,2);
                item.Visibility=Visibility.Visible;
            }else item.Visibility=Visibility.Collapsed;
            ShowSnackBite(actor,phase);
            return;
        }
        BitmapImage prop;
        if(action==null || !props.TryGetValue(action.id,out prop)){
            item.Visibility=Visibility.Collapsed;
            return;
        }
        item.Source=prop;
        item.Width=actor.Portrait.Width*.64;item.Height=actor.Portrait.Height*.39;
        Canvas.SetLeft(item,Math.Max(0,Math.Min(Width-item.Width,actor.Anchor.X-item.Width*.2)));
        Canvas.SetTop(item,actor.Anchor.Y+actor.Portrait.Height*.47-item.Height);
        Panel.SetZIndex(item,2);
        item.Visibility=action.id=="read"?Visibility.Collapsed:Visibility.Visible;
        if(action.id!="read")return;
        // The book follows the hands up from the stand, opens, turns a page and closes.
        double raise=Math.Min(1,Math.Min(phase/.18,(1-phase)/.15));
        double open=Math.Min(1,Math.Min(Math.Max(0,phase-.16)/.17,Math.Max(0,.88-phase)/.10));
        var book=(Canvas)actor.HeldBook;
        double size=actor.Portrait.Height/180;
        book.RenderTransform=new ScaleTransform(size,size);
        var leftPage=(ScaleTransform)((FrameworkElement)book.Children[0]).RenderTransform;
        var rightPage=(ScaleTransform)((FrameworkElement)book.Children[1]).RenderTransform;
        leftPage.ScaleX=.12+.88*open;
        double turning=Math.Max(0,1-Math.Abs(phase-.56)/.075);
        rightPage.ScaleX=Math.Max(.12,.12+.88*open-.82*turning);
        Canvas.SetLeft(book,actor.Anchor.X-book.Width*size*.5+(1-raise)*20*size);
        Canvas.SetTop(book,actor.Anchor.Y+(27-32*raise)*size);
        Panel.SetZIndex(book,3);
        book.Visibility=Visibility.Visible;
    }

    void ShowSnackBite(Actor actor,double phase){
        var pair=pairActivity;
        double start=actor==pair.Left?.37:actor==pair.Right?.5:.61;
        double bite=(phase-start)/.16;
        if(bite<0 || bite>=1)return;
        var cookie=actor.PairBite;
        double height=actor.Portrait.Height;
        double size=height*.063*(1-Ease((bite-.72)/.28));
        double lift=Ease(bite/.75);
        double plate=(pair.Left.Anchor.X+pair.Right.Anchor.X)/2;
        double x=plate+(actor.Anchor.X-plate)*lift;
        double y=actor.Anchor.Y+height*(.31-.27*lift);
        cookie.Width=cookie.Height=size;
        Canvas.SetLeft(cookie,x-size/2);
        Canvas.SetTop(cookie,y-size/2);
        cookie.Visibility=Visibility.Visible;
    }
}
