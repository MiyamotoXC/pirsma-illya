using System;
using System.Device.Location;
using System.Globalization;
using System.IO;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Controls;
using System.Windows;

internal partial class Pet {
    sealed class Forecast {
        public Conditions current {get;set;}
    }
    sealed class Conditions {
        public int? weather_code {get;set;}
        public double? temperature_2m {get;set;}
        public int is_day {get;set;}
        public long time {get;set;}
        public bool Southern;
        public string Key(){
            int code=weather_code??-1;
            if(code==71 || code==73 || code==75 || code==77 || code==85 || code==86)return "snow";
            if((code>=51 && code<=67) || (code>=80 && code<=82) || code>=95)return "rain";
            if(temperature_2m<=6)return "cold";
            if(temperature_2m>=30)return "hot";
            if(is_day==1 && (code==0 || code==1))return "sun";
            return "";
        }
        public bool Fresh(){
            double age=(DateTime.UtcNow-new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc)).TotalSeconds-time;
            return age>=-300 && age<2700;
        }
    }
    bool locate;
    Conditions weather;
    CancellationTokenSource weatherRequest;
    DateTime nextWeather;
    string weatherLabel;
    string weatherStatus {
        get{return weatherLabel;}
        set{weatherLabel=value;if(weatherNote!=null)weatherNote.Text=value;}
    }
    void StopWeather(){
        if(weatherRequest!=null){weatherRequest.Cancel();weatherRequest.Dispose();weatherRequest=null;}
        nextWeather=DateTime.MinValue;
        weather=null;
        weatherStatus="天气问候已关闭";
    }
    void EnableWeather(bool enabled){
        if(enabled && MessageBox.Show(preferences,
            "开启后会使用 Windows 定位，将经纬度四舍五入到 0.1° 后发送给 Open-Meteo 查询天气。正常每 30 分钟更新，失败后 10 分钟重试。桌宠不保存坐标，关闭后停止查询。是否开启？",
            "天气问候",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)!=MessageBoxResult.Yes){
            ShowPage();
            return;
        }
        locate=enabled;
        StopWeather();
        if(locate)RefreshWeather();
    }
    static Conditions QueryWeather(CancellationToken cancel){
        using(var watcher=new GeoCoordinateWatcher(GeoPositionAccuracy.Default)){
            watcher.Start(false);
            for(int i=0;i<35 && watcher.Position.Location.IsUnknown;i++){
                if(watcher.Permission==GeoPositionPermission.Denied)return null;
                if(cancel.WaitHandle.WaitOne(150))return null;
            }
            cancel.ThrowIfCancellationRequested();
            var point=watcher.Position;
            if(point==null || point.Location.IsUnknown || (DateTimeOffset.UtcNow-point.Timestamp).TotalHours>2)return null;
            var pos=point.Location;
            // Only a rounded grid point leaves the process. Never persist coordinates.
            string url=String.Format(CultureInfo.InvariantCulture,
                "https://api.open-meteo.com/v1/forecast?latitude={0:F1}&longitude={1:F1}&current=temperature_2m,weather_code,is_day&timeformat=unixtime",
                pos.Latitude,pos.Longitude);
            watcher.Stop();
            ServicePointManager.SecurityProtocol|=SecurityProtocolType.Tls12;
            var request=(HttpWebRequest)WebRequest.Create(url);
            request.AllowAutoRedirect=false;
            request.Timeout=request.ReadWriteTimeout=4500;
            request.UserAgent="DesktopPet/1.0";
            using(cancel.Register(request.Abort)){
                cancel.ThrowIfCancellationRequested();
                using(var response=request.GetResponse())
                using(var reader=new StreamReader(response.GetResponseStream())){
                    var value=new JavaScriptSerializer().Deserialize<Forecast>(reader.ReadToEnd()).current;
                    if(value==null || !value.Fresh() || !value.temperature_2m.HasValue || !value.weather_code.HasValue)return null;
                    value.Southern=pos.Latitude<0;
                    return value;
                }
            }
        }
    }
    async void RefreshWeather(){
        if(!locate || weatherRequest!=null || DateTime.UtcNow<nextWeather)return;
        var source=weatherRequest=new CancellationTokenSource();
        var cancel=source.Token;
        weatherStatus="正在获取天气 · Open-Meteo";
        Conditions value=null;
        try{value=await Task.Run(()=>QueryWeather(cancel));}
        catch(Exception ex){System.Diagnostics.Trace.WriteLine(ex.GetType().Name);}
        if(cancel.IsCancellationRequested || weatherRequest!=source)return;
        source.Dispose();weatherRequest=null;
        weather=value;
        nextWeather=DateTime.UtcNow.AddMinutes(value==null?10:30);
        weatherStatus=value==null?"位置或天气不可用 · 使用日期问候":
            String.Format("Open-Meteo · {0:0.#} °C · {1:HH:mm} 更新",value.temperature_2m,DateTime.Now);
    }
}
