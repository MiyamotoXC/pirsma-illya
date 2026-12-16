using System;
using System.Windows;
using System.Windows.Media;

// Per-actor motion arbitration. Only explicit interactions interrupt a joint action.
internal partial class Pet {
    enum State { Idle, Walking, Performing, Resting, Paired, Speaking, Dragged }
    enum Zone { Body, Head, Hand, Foot }
    Zone pressedZone;
    sealed class Dynamics {
        public readonly Cloth Hair=new Cloth(.027),Hem=new Cloth(.011);
        public Point Anchor;
        public void Simulate(Point at,double dt,double drive,double bounce){
            Vector delta=at-Anchor;Anchor=at;
            if(dt<=0 || delta.Length>140)delta=new Vector();
            double inv=1/Math.Max(.008,dt);
            drive=Math.Max(-1,Math.Min(1,drive+delta.X*inv*.0018));
            bounce=Math.Max(-1,Math.Min(1,bounce+delta.Y*inv*.002));
            Hair.Advance(dt,drive,bounce);
            Hem.Advance(dt,drive,bounce);
        }
        public State State;
        public double Energy=1,Lean,Velocity;
        public DateTime LastTick,SpeechUntil,ReactUntil,LastTouch;
        public string Reaction="neutral";
        public int TouchCount;
        public double Spring(double goal,double dt){
            // Substep a damped torsional spring even on a slow display.
            for(double left=Math.Min(.1,dt);left>0;left-=1.0/120){
                double h=Math.Min(left,1.0/120);
                Velocity+=((goal-Lean)*240-23*Velocity)*h;
                Lean+=Velocity*h;
            }
            return Lean;
        }
        public bool Busy(DateTime now){
            return SpeechUntil>now || ReactUntil>now;
        }
        public void Enter(State state,DateTime now){
            double dt=LastTick==default(DateTime)?0:Math.Max(0,Math.Min(.25,(now-LastTick).TotalSeconds));
            LastTick=now;
            Energy=Math.Max(0,Math.Min(1,Energy+dt*(State==Pet.State.Walking?-.006:State==Pet.State.Resting?.13:.009)));
            State=state;
        }
        public string Expression(DateTime now,string motion){
            if(now<ReactUntil)return Reaction;
            if(motion=="sleep")return "sleepy";
            if(motion=="pairSurprise" || motion=="hop")return "surprise";
            if(motion=="wave" || motion=="cheer" || motion=="pairHug" || motion=="pairSnack")return "happy";
            return "neutral";
        }
    }
    static Zone Hit(double x,double y){
        if(y<.36)return Zone.Head;
        if(y>.76)return Zone.Foot;
        if(x<.38 || x>.62)return Zone.Hand;
        return Zone.Body;
    }
    static Zone Hit(Actor actor,System.Windows.Input.MouseEventArgs e){
        var p=e.GetPosition(actor.Portrait);
        return Hit(p.X/actor.Portrait.ActualWidth,p.Y/actor.Portrait.ActualHeight);
    }
    void React(Actor a,Zone zone){
        var now=DateTime.UtcNow;
        var d=a.Body;
        d.TouchCount=(now-d.LastTouch).TotalSeconds<1.4?d.TouchCount+1:1;
        d.LastTouch=now;
        bool startled=d.TouchCount>=3;
        d.Reaction=startled?"surprise":zone==Zone.Head?"content":zone==Zone.Hand?"happy":zone==Zone.Foot?"surprise":"neutral";
        d.ReactUntil=now.AddSeconds(1.3);
        string[] options=startled?new[]{"shake","hop"}:
            zone==Zone.Head?new[]{"nod","cheer"}:
            zone==Zone.Hand?new[]{"wave","stretch"}:
            zone==Zone.Foot?new[]{"hop","duckSit"}:null;
        PetMotion motion;
        if(options==null || !motions.TryGetValue(options[interactionRandom.Next(options.Length)],out motion))
            PlayRandomMotion(a);
        else BeginMotion(motion,a);
    }
    PetMotion Resolve(Actor a,DateTime now){
        var d=a.Body;
        var next=a.Chosen;
        State state;
        if(dragging && pressed && a==dragActor){state=State.Dragged;next=null;}
        else if(pairActivity!=null && pairActivity.Includes(a))state=State.Paired;
        else if(d.SpeechUntil>now)state=State.Speaking;
        else if(next!=null)state=(next.id=="duckSit" || next.id=="sit" || next.id=="sleep" || next.id=="sideLay")?State.Resting:State.Performing;
        else if(!d.Busy(now) && CanRoam(a) && motions.TryGetValue("walk",out next))state=State.Walking;
        else state=State.Idle;
        d.Enter(state,now);
        return next;
    }
    bool CheckDynamics(){
        if(Hit(.5,.2)!=Zone.Head || Hit(.26,.52)!=Zone.Hand || Hit(.5,.52)!=Zone.Body || Hit(.5,.9)!=Zone.Foot)return false;
        var d=new Dynamics();
        for(int i=0;i<120;i++)d.Spring(1,1.0/60);
        if(Math.Abs(d.Lean-1)>.001)return false;
        for(int i=0;i<600;i++){
            d.Simulate(new Point(i%128,0),1.0/60,Math.Sin(i*.1),Math.Cos(i*.1));
            if(!d.Hair.Valid() || !d.Hem.Valid())return false;
        }
        if(Math.Abs(d.Hem.Value)+Math.Abs(d.Hair.Value)<.002)return false;
        for(int i=0;i<180;i++)d.Simulate(new Point(),1.0/60,0,0);
        if(Math.Abs(d.Hem.Value)>.02 || Math.Abs(d.Hair.Value)>.02)return false;
        foreach(var a in actors){
            if(a.Walk==null)return false;
            foreach(var rig in a.Walk){
                foreach(double travel in new[]{24.0,100.0,244.0}){
                    for(int i=0;i<=120;i++){
                        double p=i/120.0;
                        rig.Step(p,travel,0);
                        if(!(rig.Error<.001))return false;
                    }
                    foreach(double begin in new[]{.1,.6}){
                        rig.Step(begin,travel,0);
                        Point start=rig.Support(begin);
                        rig.Step(begin+.3,travel,0);
                        Point end=rig.Support(begin+.3);
                        if(Math.Abs(end.X-start.X+.3*travel)>.001 || Math.Abs(start.Y-end.Y)>.001)return false;
                    }
                }
            }
            a.Motion=motions["walk"];
            a.WalkDirection=new Vector(1,0);a.WalkFacing=1;
            ApplyPose(a,.1);
            a.WalkFacing=-1;
            ApplyPose(a,.12);
            if(a.TurnFrom==null || !a.TurnFrom.IsFrozen)return false;
            ApplyPose(a,.35);
            if(a.TurnFrom!=null)return false;
            a.Motion=null;
            ApplyPose(a,.4);
        }
        return true;
    }
}
