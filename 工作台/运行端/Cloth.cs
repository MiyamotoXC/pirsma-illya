using System;
using System.Windows;

// A pinned row with structural, shear and bend links, in local screen coordinates.
internal sealed class Cloth {
    const int Cols=5,Rows=5;
    readonly Point[] rest=new Point[Cols*Rows],pos=new Point[Cols*Rows],old=new Point[Cols*Rows];
    readonly double rate;
    double accumulator,previous,velocity;
    const double Step=1.0/120;
    public double Value {get;private set;}
    public double Lift {get;private set;}
    public Cloth(double stiffness){
        rate=stiffness;
        for(int y=0;y<Rows;y++)for(int x=0;x<Cols;x++){
            int i=y*Cols+x;
            rest[i]=old[i]=pos[i]=new Point((x-2)*(.56+.11*y),y);
        }
    }
    void Link(int a,int b,double weight){
        Vector d=pos[b]-pos[a];
        double length=d.Length;
        if(length<1e-8)return;
        Vector correction=d*((1-(rest[b]-rest[a]).Length/length)*weight);
        if(a<Cols)pos[b]-=correction;
        else{pos[a]+=correction*.5;pos[b]-=correction*.5;}
    }
    public void Advance(double dt,double drive,double bounce){
        accumulator+=Math.Max(0,Math.Min(.08,dt));
        while(accumulator>=Step){
            accumulator-=Step;
            double next=previous+(drive-previous)*.19;
            double speed=next-previous;
            double inertia=Math.Max(-.042,Math.Min(.042,(velocity-speed)*.48));
            previous=next;velocity=speed;
            for(int i=Cols;i<pos.Length;i++){
                Point p=pos[i];
                Vector v=(p-old[i])*.935;
                old[i]=p;
                double depth=(i/Cols)/4.0;
                var wind=new Vector((-.014*drive+inertia)*depth,.002-.012*bounce*depth);
                pos[i]=p+v+wind+(rest[i]-p)*rate;
            }
            for(int pass=0;pass<4;pass++){
                for(int i=Cols;i<pos.Length;i++){
                    int x=i%Cols;
                    Link(i-Cols,i,.93);
                    if(x>0){Link(i-1,i,.83);Link(i-Cols-1,i,.38);}
                    if(x+1<Cols)Link(i-Cols+1,i,.38);
                    if(i>=2*Cols)Link(i-2*Cols,i,.29);
                }
                // Rounded torso collider. Keep the two side panels outside the body.
                for(int i=Cols;i<pos.Length;i++){
                    int side=i%Cols-2;
                    if(side==0)continue;
                    double dy=pos[i].Y-2.1;
                    double limit=Math.Sqrt(Math.Max(0,.34-.075*dy*dy));
                    if(pos[i].X*Math.Sign(side)<limit)pos[i].X=limit*Math.Sign(side);
                }
            }
        }
        int end=pos.Length-1;
        Value=Math.Max(-1,Math.Min(1,(pos[end].X+pos[end-Cols+1].X)*.85));
        Lift=Math.Max(-1,Math.Min(1,(pos[end].Y-pos[end-Cols+1].Y)*1.2));
    }
    public bool Valid(){
        for(int i=0;i<pos.Length;i++)
            if(!((pos[i]-rest[i]).Length<(i<Cols?.0001:2.5)))return false;
        return true;
    }
}
