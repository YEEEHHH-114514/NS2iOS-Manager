using System;
using System.IO;
using System.Diagnostics;
using System.Linq;
using System.Reflection;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;

public class UsbDevice { public string serial,bundle; public string name {get;set;} }
public class UsbEvent { public UsbDevice[] devices; public string status,error,message; public long done,total,current,length,eta; public double speed; public bool verifying; }
public partial class Manager {
    void SendResources() {
        var g=games.SelectedItem as Game;
        if(!busy && g!=null)new UsbWindow(w,g,files.SelectedItem as string).Show();
    }
}
public class UsbWindow {
    Window w;
    ComboBox devices,sources;
    Button start,detect,close;
    TextBlock progress;
    TextBox info;
    ProgressBar bar,fileBar;
    TextBlock fileText,speed;
    CheckBox replace;
    bool running,sending;
    string stop;
    T Get<T>(string n) where T:class {return w.FindName(n) as T;}
    public UsbWindow(Window owner,Game game,string chosen) {
        using(var s=Assembly.GetExecutingAssembly().GetManifestResourceStream("Usb.xaml"))
            w=(Window)XamlReader.Load(s);
        w.Icon=Manager.AppIcon();
        w.Owner=owner;
        Get<TextBlock>("GameName").Text=game.alias;
        Get<TextBlock>("Target").Text="设备上的目标目录   /   Documents/ns2ios/games/"+game.id;
        sources=Get<ComboBox>("Sources"); devices=Get<ComboBox>("Devices");
        sources.ItemsSource=game.data.Where(x=>x.size>0).Select(x=>x.path).ToArray();
        sources.SelectedItem=chosen;
        if(sources.SelectedIndex<0)sources.SelectedIndex=0;
        start=Get<Button>("Start"); detect=Get<Button>("Discover"); close=Get<Button>("CloseDialog");
        bar=Get<ProgressBar>("Bar");progress=Get<TextBlock>("ProgressText");
        fileBar=Get<ProgressBar>("FileBar");fileText=Get<TextBlock>("FileText");speed=Get<TextBlock>("Speed");
        info=Get<TextBox>("Message");replace=Get<CheckBox>("Replace");
        devices.SelectionChanged+=(o,e)=>Buttons();
        detect.Click+=async(o,e)=>await Run(false);
        start.Click+=async(o,e)=>await Run(true);
        close.Click+=(o,e)=>{if(!running)w.Close();else Pause();};
        w.Closing+=(o,e)=>{if(running){e.Cancel=true;Pause();}};
        w.Loaded+=async(o,e)=>await Run(false);
    }
    public void Show(){w.ShowDialog();}
    void Pause(){
        if(!sending)return;
        File.WriteAllText(stop,"pause");
        info.Text="正在暂停，请保持连接直至操作结束。";
        close.IsEnabled=false;
    }
    void Buttons(){
        devices.IsEnabled=sources.IsEnabled=detect.IsEnabled=replace.IsEnabled=!running;
        start.IsEnabled=!running && devices.SelectedItem!=null && sources.SelectedItem!=null;
        close.Content=sending?"暂停":"关闭";
        close.IsEnabled=!running||sending;
    }
    internal void UpdateProgress(UsbEvent msg) {
        if(msg.total>0){
            bar.IsIndeterminate=false;
            bar.Value=100.0*msg.done/msg.total;
            fileBar.Value=msg.length==0?100:100.0*msg.current/msg.length;
            var unit=msg.total>=1073741824?1073741824.0:1048576.0;
            progress.Text=String.Format("总进度  {0:0.0}%    ·    {1:0.00} / {2:0.00} {3}",bar.Value,msg.done/unit,msg.total/unit,unit>1048576?"GiB":"MiB");
            fileText.Text=String.Format("当前文件  {0:0.0}%    ·    {1}",fileBar.Value,msg.status);
            speed.Text=msg.speed>0?String.Format("{0:0.0} MiB/s  ·  传输剩余约 {1:D2}:{2:D2}",msg.speed,msg.eta/60,msg.eta%60):"";
            info.Text="传输中，请保持 USB 连接。";
        }else if(msg.status!=null)info.Text=msg.status;
        if(msg.verifying) speed.Text="校验与写入中";
        if(msg.message!=null){
            bar.IsIndeterminate=false;bar.Value=fileBar.Value=100;
            progress.Text="100%    ·    资源校验完成";
            speed.Text="";fileText.Text="设备资源已就绪";info.Text=msg.message;
        }
    }
    async Task Run(bool send) {
        if(running)return;
        var dev=devices.SelectedItem as UsbDevice;
        if(send && dev==null)return;
        running=true; sending=send;
        if(!send)devices.ItemsSource=null;
        stop=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N")+".stop");
        Buttons();
        bar.Value=0;bar.IsIndeterminate=true;
        speed.Text="";fileBar.Value=0;fileText.Text="等待传输";
        progress.Text=send?"正在检查设备和资源…":"正在检测 USB 设备和 ns2ios 文件共享…";
        info.Text="";
        try {
            var args=send?new[]{"send",dev.serial,dev.bundle,(string)sources.SelectedItem,replace.IsChecked==true?"1":"0",stop}:new[]{"list"};
            var parser=new JavaScriptSerializer();
            bool complete=false;
            using(var proc=Process.Start(Manager.Python("usb_transfer.py",args))) {
                var err=proc.StandardError.ReadToEndAsync();
                string line;
                while((line=await proc.StandardOutput.ReadLineAsync())!=null){
                    if(!line.StartsWith("{"))continue;
                    var msg=parser.Deserialize<UsbEvent>(line);
                    if(msg.error!=null)throw new Exception(msg.error);
                    if(msg.devices!=null){
                        devices.ItemsSource=msg.devices;
                        if(msg.devices.Length==1)devices.SelectedIndex=0;
                        progress.Text=msg.devices.Length==1?"已连接，可直接传输。":"请选择要接收资源的设备和应用。";
                        complete=true;
                    }
                    UpdateProgress(msg);
                    if(msg.message!=null)complete=true;
                }
                await Task.Run(()=>proc.WaitForExit());
                var stderr=await err;
                if(!complete || proc.ExitCode!=0)throw new Exception(stderr.Length>0?stderr:"设备连接已中断，请重新检测。");
            }
            SupportLog.Write(send?"usb send complete":"usb list complete");
        } catch(Exception ex){
            SupportLog.Signal(send?"usb send":"usb list",ex.Message,true);
            speed.Text="";
            progress.Text=send?(ex.Message.Contains("暂停")?"已暂停，可再次开始传输":"未完成传输"):"未建立连接";
            info.Text=ex.Message;
        } finally {
            if(File.Exists(stop))File.Delete(stop);
            running=false;sending=false;bar.IsIndeterminate=false;Buttons();
        }
    }
}
