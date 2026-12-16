using System;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Runtime.InteropServices;

internal partial class Pet {
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(long point);
    int CheckSwitch(Application app){
        testingSettings=true;
        ShowActivated=false;
        Topmost=true;
        roaming=true;
        PlaceSingle(new Point(1160,340));
        var order=new[]{"illya","illya+kuro+miyu","miyu","kuro+miyu","illya+kuro","kuro","illya+miyu","illya+kuro+miyu","illya"};
        int step=0,bad=0;
        var timer=new DispatcherTimer{Interval=TimeSpan.FromSeconds(2.2)};
        timer.Tick+=delegate{
            try{
                var h=new WindowInteropHelper(this).Handle;
                var bmp=new RenderTargetBitmap((int)Width,(int)Height,96,96,PixelFormats.Pbgra32);
                bmp.Render(stage);
                var raw=new byte[bmp.PixelWidth*bmp.PixelHeight*4];bmp.CopyPixels(raw,bmp.PixelWidth*4,0);
                if(party!=order[step] || actors.Count!=party.Split('+').Length)bad++;
                Console.WriteLine(party+" roaming="+roaming);
                foreach(var a in actors){
                    var p=a.Portrait;
                    var rect=p.TransformToAncestor(stage).TransformBounds(new Rect(p.RenderSize));
                    int hits=0,alpha=0;
                    for(int y=Math.Max(0,(int)rect.Top);y<Math.Min(rect.Bottom,bmp.PixelHeight);y+=4)
                    for(int x=Math.Max(0,(int)rect.Left);x<Math.Min(rect.Right,bmp.PixelWidth);x+=4){
                        if(raw[4*(y*bmp.PixelWidth+x)+3]<60)continue;
                        alpha++;
                        var pt=stage.PointToScreen(new Point(x,y));
                        if(WindowFromPoint(((long)(int)pt.Y<<32)|(uint)(int)pt.X)==h)hits++;
                    }
                    Console.WriteLine("{0} alpha={1} hits={2}",a.Person.id,alpha,hits);
                    if(double.IsNaN(rect.Width+rect.Height+rect.X+rect.Y) || hits<20 || alpha<50)bad++;
                }
                step++;
                if(step<order.Length){
                    if(step==5)roaming=false;
                    if(step%2==1)choices[order[step]].RaiseEvent(new RoutedEventArgs(MenuItem.ClickEvent));
                    else SelectParty(order[step]);
                    return;
                }
            }catch(Exception e){Console.WriteLine(e);bad++;}
            timer.Stop();Close();
        };
        timer.Start();
        app.Run(this);
        return bad;
    }
}
