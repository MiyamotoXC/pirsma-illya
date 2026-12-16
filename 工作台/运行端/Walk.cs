using System;
using System.IO;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

// Masks and joint landmarks are in the original 768px walk sheets.
internal sealed class WalkRig {
    static readonly Rect Sheet=new Rect(0,0,768,768);
    readonly DrawingGroup root=new DrawingGroup();
    readonly DrawingGroup upperA,upperB;
    readonly Leg near,far;
    readonly bool diagonal;
    public readonly DrawingImage Image;

    public sealed class Landmark {
        public int frame {get;set;}
        public string mask {get;set;}
        public double[] hip {get;set;}
        public double[] knee {get;set;}
        public double[] sole {get;set;}
        public double center {get;set;}
        public Point Joint(double[] xy){
            if(xy==null || xy.Length!=2 || !Array.TrueForAll(xy,z=>z>=0 && z<=768))
                throw new InvalidDataException("Invalid joint");
            return new Point(xy[0],xy[1]);
        }
    }
    public sealed class View {
        public Landmark far {get;set;}
        public Landmark near {get;set;}
        public string[] edges {get;set;}
    }
    public sealed class Profile {
        public int version {get;set;}
        public View side {get;set;}
        public View angle {get;set;}
    }
    public static WalkRig[] Load(string file,BitmapImage[] frames){
        if(!File.Exists(file) || frames.Length!=4 || !Array.TrueForAll(frames,f=>f.PixelWidth==768 && f.PixelHeight==768))return null;
        try {
            var data=new JavaScriptSerializer().Deserialize<Profile>(File.ReadAllText(file));
            if(data.version!=1)return null;
            return new[]{new WalkRig(data.side,frames,0),new WalkRig(data.angle,frames,2)};
        }catch(Exception ex){System.Diagnostics.Trace.WriteLine(file+" "+ex.Message);return null;}
    }
    static DrawingGroup Part(BitmapImage frame,Geometry mask){
        mask.Freeze();
        return new DrawingGroup{ClipGeometry=mask,Children={new ImageDrawing(frame,Sheet)}};
    }
    static DrawingGroup Upper(BitmapImage frame,string edge){
        return Part(frame,Geometry.Parse("M0,0 H768 V500 L"+edge+" L0,680 Z"));
    }
    sealed class Leg {
        readonly MatrixTransform thigh=new MatrixTransform(),shin=new MatrixTransform();
        readonly Point hip,knee,sole;
        readonly double center;
        public Leg(DrawingGroup root,BitmapImage frame,string contour,Point h,Point k,Point foot,double target){
            hip=h;knee=k;sole=foot;center=target;
            var outline=Geometry.Parse("M"+contour+" Z");
            // Overlap inside the knee so the two rotating pieces stay connected.
            var top=new RectangleGeometry(new Rect(0,0,768,k.Y+4));
            var bottom=new RectangleGeometry(new Rect(0,k.Y-4,768,768-k.Y+4));
            var upper=Part(frame,Geometry.Combine(outline,top,GeometryCombineMode.Intersect,null));
            var lower=Part(frame,Geometry.Combine(outline,bottom,GeometryCombineMode.Intersect,null));
            upper.Transform=thigh;lower.Transform=shin;
            root.Children.Add(lower);root.Children.Add(upper);
        }
        public Point Contact;
        public double Error;
        public void Move(double reach,double swing,double rise){
            double lift=swing*swing;
            var target=new Point(center+reach,sole.Y+rise-33*lift);
            // Two-link IK. Limit change from the illustrated rest angle to protect the seam.
            Vector upper=knee-hip, lower=sole-knee, goal=target-hip;
            double cosine=(goal.LengthSquared-upper.LengthSquared-lower.LengthSquared)/(2*upper.Length*lower.Length);
            double desired=Math.Acos(Math.Max(-1,Math.Min(1,cosine)))*180/Math.PI;
            double rest=Vector.AngleBetween(upper,lower);
            double bend=Math.Max(-4,Math.Min(5+8*lift,desired-rest));
            var flex=Matrix.Identity;
            flex.RotateAt(bend,knee.X,knee.Y);
            Vector bent=flex.Transform(sole)-hip;
            var m=Matrix.Identity;
            m.RotateAt(Vector.AngleBetween(bent,goal),hip.X,hip.Y);
            // Absorb residual reach along the limb axis, preserving transverse width.
            double axis=Vector.AngleBetween(new Vector(0,1),goal);
            m.RotateAt(-axis,hip.X,hip.Y);
            m.ScaleAt(1,goal.Length/bent.Length,hip.X,hip.Y);
            m.RotateAt(axis,hip.X,hip.Y);
            thigh.Matrix=m;
            shin.Matrix=flex*m;
            Contact=shin.Matrix.Transform(sole);
            Error=(Contact-target).Length;
        }
    }
    Leg Bind(Landmark bone,BitmapImage[] frames,int offset){
        Point h=bone.Joint(bone.hip),k=bone.Joint(bone.knee),s=bone.Joint(bone.sole);
        if(k.Y-h.Y<12 || s.Y-k.Y<12 || bone.frame<0 || bone.frame>1 ||
           !(bone.center>=0 && bone.center<=768))throw new InvalidDataException("Invalid walk landmarks");
        return new Leg(root,frames[offset+bone.frame],bone.mask,h,k,s,bone.center);
    }
    readonly RotateTransform lean=new RotateTransform(0,384,490);
    readonly MatrixTransform hair=new MatrixTransform(),hem=new MatrixTransform();
    // Join the head and hem to a stable torso at y=305 and y=466.
    DrawingGroup Dressed(DrawingGroup layer){
        var result=new DrawingGroup();
        double[] rows={0,305,466,768};
        var transforms=new Transform[]{hair,Transform.Identity,hem};
        for(int i=0;i<3;i++){
            var clip=new RectangleGeometry(new Rect(0,rows[i]-.7,768,rows[i+1]-rows[i]+1.4));
            clip.Freeze();
            result.Children.Add(new DrawingGroup{Transform=transforms[i],ClipGeometry=clip,Children={layer}});
        }
        return result;
    }
    public void Drape(double hairX,double hemX,double lift){
        double skew=hairX*.022;
        hair.Matrix=new Matrix(1,0,skew,1,-305*skew,0);
        hem.Matrix=new Matrix(1,0,hemX*.044,1+lift*.025,-466*hemX*.044,-466*lift*.025);
    }
    readonly double separation;
    WalkRig(View data,BitmapImage[] frames,int view){
        diagonal=view!=0;
        root.Children.Add(new GeometryDrawing(Brushes.Transparent,null,new RectangleGeometry(Sheet)));
        far=Bind(data.far,frames,view);near=Bind(data.near,frames,view);
        separation=(data.near.center-data.far.center)*.5;
        upperA=Upper(frames[view],data.edges[0]);
        upperB=Upper(frames[view+1],data.edges[1]);
        root.Children.Add(new DrawingGroup{Transform=lean,Children={Dressed(upperA),Dressed(upperB)}});
        Image=new DrawingImage(root);
    }
    public double Error {get{return Math.Max(near.Error,far.Error);}}
    public Point Support(double phase){return phase<.5?near.Contact:far.Contact;}
    public static double Rise(double phase){
        double s=Math.Sin(phase*2*Math.PI);
        return 10*s*s;
    }
    public void Step(double phase,double travel,double tilt){
        double t=phase*2*Math.PI;
        double stride=Math.Min(61,travel*.25);
        // The planted sole moves backwards at desktop speed. Ease only at toe-off.
        double half=phase<.5?phase*2:(phase-.5)*2;
        double p=half<.08 ? half*half*(2/.08-half/(.08*.08)) :
                 half>.92 ? 1-(1-half)*(1-half)*(2/.08-(1-half)/(.08*.08)) : half;
        double reach=(phase<.5?1:-1)*stride*(1-2*p)-separation*(diagonal?.45:.9);
        double lift=Math.Sin(t);
        double mix=.5-.5*Math.Cos(t-.18);
        mix=mix*mix*(3-2*mix);
        double rise=Rise(phase);
        double sweep=9*Math.Sin(2*t)*lift*lift;
        far.Move(-reach-(lift>0?sweep:0),Math.Max(0,lift),rise);
        near.Move(reach-(lift<0?sweep:0),Math.Max(0,-lift),rise);
        lean.Angle=tilt;
        upperA.Opacity=1-Math.Pow(mix,4);
        upperB.Opacity=mix;
    }
}
