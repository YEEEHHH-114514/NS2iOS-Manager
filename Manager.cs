using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using Forms=System.Windows.Forms;
using P=System.IO.Path;

[assembly: AssemblyVersion("0.80.0.0")]
[assembly: AssemblyProduct("NS2iOS Manager")]
public class Package { public string path, version, chain, bundle; }
public class DataFolder { public string path; public long size; public string[] shaders; public bool dlc; }
public class Game {
    public string alias {get;set;}
    public string id {get;set;} public string name {get;set;} public string state {get;set;}
    public Package[] packages; public DataFolder[] data; public string[] inputs,caches;
}
public class Index { public Game[] games; public int count,archived; public string[] errors,warnings;
    public string[] Messages {get{return (errors??new string[0]).Concat(warnings??new string[0]).ToArray();}}
}
public class BuildResult { public string error,path,guard; public string[] games,notes,confirm; public int count; public bool cached; }
public class HistoryImport { public string error; public int found,accepted,added,duplicates,skipped; public string[] titles,issues; }
public partial class Manager {
    internal static readonly string home=AppDomain.CurrentDomain.BaseDirectory;
    internal static System.Windows.Media.ImageSource AppIcon() {
        try {
            using(var s=Assembly.GetExecutingAssembly().GetManifestResourceStream("NS.ico")) {
                if(s!=null) {
                    var dec=new System.Windows.Media.Imaging.IconBitmapDecoder(s,System.Windows.Media.Imaging.BitmapCreateOptions.PreservePixelFormat,System.Windows.Media.Imaging.BitmapCacheOption.OnLoad);
                    if(dec.Frames.Count>0) return dec.Frames[dec.Frames.Count-1];
                }
            }
        } catch {}
        return null;
    }
    static readonly string config=P.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"NS2iOSManager","roots.txt");
    internal Window w;
    T C<T>(string key) where T:class { return (T)w.FindName(key); }
    Button B(string key) {return C<Button>(key);}
    ComboBox roots,files;
    ListBox games;
    List<string> paths=new List<string>();
    readonly string[] standard={P.Combine(home,"Converted"),P.Combine(home,"Games")};
    readonly List<FileSystemWatcher> observers=new List<FileSystemWatcher>();
    readonly System.Windows.Threading.DispatcherTimer debounce=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromMilliseconds(1400)};
    bool watching;
    void Changed(object sender,FileSystemEventArgs e) {
        if(Under(P.Combine(standard[0],"NS2iOS-Output"),e.FullPath))return;
        w.Dispatcher.BeginInvoke(new Action(()=>{
            if(!watching)return;
            debounce.Stop(); debounce.Start();
        }));
    }
    void Watch() {
        watching=true;
        debounce.Tick+=async(o,e)=>{
            if(busy||!w.IsEnabled)return;
            debounce.Stop();
            await Scan();
        };
        foreach(var folder in standard){
            var obs=new FileSystemWatcher(folder){IncludeSubdirectories=true,
                NotifyFilter=NotifyFilters.DirectoryName|NotifyFilters.FileName|NotifyFilters.LastWrite};
            obs.Created+=Changed; obs.Deleted+=Changed; obs.Renamed+=Changed; obs.Changed+=Changed;
            observers.Add(obs);obs.EnableRaisingEvents=true;
        }
        w.Closed+=(o,e)=>{watching=false;debounce.Stop();foreach(var obs in observers)obs.Dispose();};
    }
    Index index;
    string report,output;
    bool busy;
    readonly string keysDir=P.Combine(home,"Keys-Firmware");
    Dictionary<string,string> keyResult;
    bool keyChecking;
    readonly System.Windows.Threading.DispatcherTimer keyDebounce=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromMilliseconds(1200)};
    FileSystemWatcher keyWatcher;
    static readonly System.Windows.Media.Brush KeyGood=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0x12,0x65,0x5C));
    static readonly System.Windows.Media.Brush KeyBad=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0xB3,0x26,0x1E));
    static readonly System.Windows.Media.Brush KeyWarn=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0x8A,0x5A,0x00));
    internal static ProcessStartInfo Python(string script, string[] args) {
        var start=new ProcessStartInfo(P.Combine(home,@"Runtime\python.exe"));
        start.WorkingDirectory=P.Combine(home,"Runtime");
        start.Arguments="-B -X utf8 "+script+" "+String.Join(" ",args.Select(x=>"\""+x+(x.EndsWith("\\")?"\\":"")+"\""));
        start.UseShellExecute=false; start.CreateNoWindow=true;
        start.RedirectStandardOutput=true; start.RedirectStandardError=true;
        start.StandardOutputEncoding=Encoding.UTF8; start.StandardErrorEncoding=Encoding.UTF8;
        // Embedded Python must not inherit another installation's search paths,
        // codec, startup flags or user packages. Keep the parent environment intact.
        foreach(string key in start.EnvironmentVariables.Keys.Cast<string>().ToArray())
            if(key.StartsWith("PYTHON",StringComparison.OrdinalIgnoreCase))
                start.EnvironmentVariables.Remove(key);
        start.EnvironmentVariables["PYTHONNOUSERSITE"]="1";
        start.EnvironmentVariables["PYTHONHOME"]=P.Combine(home,"Runtime");
        start.EnvironmentVariables["PYTHONUTF8"]="1";
        start.EnvironmentVariables["PYTHONDONTWRITEBYTECODE"]="1";
        return start;
    }
    static T Run<T>(params string[] args) { return RunScript<T>("library.py",args); }
    internal static T RunScript<T>(string script, params string[] args) {
        var start=Python(script,args);
        using(var p=Process.Start(start)) {
            var error=p.StandardError.ReadToEndAsync();
            var result=p.StandardOutput.ReadToEnd();
            p.WaitForExit();
            if(p.ExitCode!=0) {
                SupportLog.Write("helper exit="+p.ExitCode);
                SupportLog.Signal("helper",error.Result,true);
                throw new Exception(String.IsNullOrWhiteSpace(error.Result)?result:error.Result);
            }
            return new JavaScriptSerializer{MaxJsonLength=32*1024*1024}.Deserialize<T>(result);
        }
    }
    void Tell(string msg) { SupportLog.Signal("manager",msg); MessageBox.Show(w,msg,"NS2iOS Manager"); }
    bool Ask(string msg) { return MessageBox.Show(w,msg,"NS2iOS Manager",MessageBoxButton.YesNo,MessageBoxImage.Question)==MessageBoxResult.Yes; }
    void Status(string s) { C<TextBlock>("Status").Text=s; }
    void Lock(bool value) {
        busy=value;
        C<CheckBox>("AutoDeploy").IsEnabled=!value;
        C<ProgressBar>("Progress").IsIndeterminate=value;
        C<ProgressBar>("Progress").Visibility=value?Visibility.Visible:Visibility.Collapsed;
        foreach(var k in new[]{"Add","Refresh","Forget","Packer","Convert","Export","ImportHistory"}) B(k).IsEnabled=!value;
        Actions();
    }
    void Actions() {
        var f=files.SelectedItem as string;
        B("Copy").IsEnabled=B("Locate").IsEnabled=f!=null;
        B("Export").IsEnabled=!busy && f!=null && (f.EndsWith(".ipa",StringComparison.OrdinalIgnoreCase)||File.Exists(P.Combine(f,"romfs.img")));
        B("Forget").IsEnabled=!busy && roots.SelectedItem!=null && !standard.Contains((string)roots.SelectedItem,StringComparer.OrdinalIgnoreCase);
        B("OpenRoot").IsEnabled=Directory.Exists((string)roots.SelectedItem);
        B("Packer").IsEnabled=!busy && paths.Count>0;
        B("Convert").IsEnabled=!busy && paths.Count>0;
        B("KeyCheck").IsEnabled=!busy && !keyChecking;
        B("Output").IsEnabled=Directory.Exists(output);
        B("Report").IsEnabled=report!=null;
        var picked=games.SelectedItem as Game;
        B("Send").IsEnabled=!busy && picked!=null && picked.data.Any(d=>d.size>0);
    }
    void KeyChanged() {
        w.Dispatcher.BeginInvoke(new Action(()=>{ keyDebounce.Stop(); keyDebounce.Start(); }));
    }
    void WatchKeys() {
        try {
            Directory.CreateDirectory(keysDir);
            keyWatcher=new FileSystemWatcher(keysDir){IncludeSubdirectories=true,
                NotifyFilter=NotifyFilters.DirectoryName|NotifyFilters.FileName|NotifyFilters.LastWrite|NotifyFilters.Size};
            FileSystemEventHandler h=(o,e)=>KeyChanged();
            keyWatcher.Created+=h; keyWatcher.Deleted+=h; keyWatcher.Changed+=h;
            keyWatcher.Renamed+=(o,e)=>KeyChanged();
            keyDebounce.Tick+=async(o,e)=>{keyDebounce.Stop();await CheckKeys();};
            keyWatcher.EnableRaisingEvents=true;
            w.Closed+=(o,e)=>{keyDebounce.Stop();if(keyWatcher!=null)keyWatcher.Dispose();};
        } catch {}
    }
    async Task CheckKeys() {
        if(keyChecking) return;
        keyChecking=true; Actions();
        try {
            var r=await Task.Run(()=>RunScript<Dictionary<string,string>>("keycheck.py",keysDir));
            keyResult=r;
            var label=C<TextBlock>("KeyStatus");
            label.Text=r.ContainsKey("summary")?r["summary"]:r.ContainsKey("error")?"密钥固件检测失败："+r["error"]:"密钥固件检测完成";
            bool ready=r.ContainsKey("ready") && r["ready"]=="true";
            bool keysOk=r.ContainsKey("prod_state") && r["prod_state"]=="ok";
            label.Foreground=ready?KeyGood:(keysOk?KeyWarn:KeyBad);
        } catch(Exception e) {
            keyResult=null;
            var label=C<TextBlock>("KeyStatus");
            label.Text="密钥固件检测失败："+e.Message;
            label.Foreground=KeyBad;
        } finally { keyChecking=false; Actions(); }
    }
    internal async Task<bool> RecheckKeys() { await CheckKeys(); return keyResult!=null; }
    internal Dictionary<string,string> KeyResult { get { return keyResult; } }
    internal string KeysDir { get { return keysDir; } }
    static bool Under(string root,string path) {
        var r=P.GetFullPath(root).TrimEnd('\\');
        var p=P.GetFullPath(path).TrimEnd('\\');
        return p.Equals(r,StringComparison.OrdinalIgnoreCase) || p.StartsWith(r+"\\",StringComparison.OrdinalIgnoreCase);
    }
    string Pick(string title) {
        using(var d=new Forms.FolderBrowserDialog{Description=title,ShowNewFolderButton=true}) {
            return d.ShowDialog()==Forms.DialogResult.OK ? d.SelectedPath:null;
        }
    }
    async Task ImportHistory() {
        if(busy)return;
        var folder=Pick("选择可信的历史 IPA 文件夹。将递归导入游戏程序，不移动原文件，不持续监控此目录。");
        if(folder==null)return;
        Lock(true);
        Status("正在查找历史 IPA、校验并归档游戏程序…");
        HistoryImport result=null;
        try {
            result=await Task.Run(()=>Run<HistoryImport>("--import-history",folder));
            if(!String.IsNullOrEmpty(result.error))throw new Exception(result.error);
        }catch(Exception e){
            SupportLog.Signal("history",e.Message,true);
            Status("历史 IPA 导入未完成");
            Tell(e.Message);
            return;
        }finally{Lock(false);}
        if(result.accepted>0 || result.added>0)await Scan();
        var summary=String.Format("扫描 {0} 个 IPA，识别 {1} 个游戏包，新增 {2} 个程序版本，去重 {3} 个",
            result.found,result.accepted,result.added,result.duplicates);
        Status(summary);
        var lines=new List<string>{summary,"跳过无关包 "+result.skipped+" 个，异常 "+result.issues.Length+" 项。"};
        if(result.titles.Length>0)lines.Add("\n已归档游戏\n"+String.Join("\n",result.titles.Take(8))+(result.titles.Length>8?"\n…":""));
        if(result.issues.Length>0)lines.Add("\n请检查以下项目\n"+String.Join("\n",result.issues.Take(5))+(result.issues.Length>5?"\n…":""));
        if(result.found==0)lines.Add("\n所选文件夹及其子目录中没有 IPA 文件。");
        Tell(String.Join("\n",lines));
    }
    async Task Scan() {
        if(busy) return;
        Lock(true); Status("正在扫描游戏目录、归档程序并核对历史 IPA…");
        var outRoot=paths.Count==0?null:P.Combine(paths[0],"NS2iOS-Output");
        if(output==null || outRoot==null || !Under(outRoot,output) || !Directory.Exists(output))output=outRoot;
        var list=new[]{"--archive"}.Concat(paths).ToArray();
        try {
            index=await Task.Run(()=>Run<Index>(list));
            SupportLog.Write("scan packages="+index.count+" issues="+index.Messages.Length);
            foreach(var msg in index.Messages.Take(5))SupportLog.Signal("scan",msg);
            Filter();
            Status(String.Format("永久库 {0} 款    ·    {1} 个游戏 IPA    ·    {2} 条扫描提示",index.archived,index.count,index.Messages.Length));
        } catch(Exception e) { Status("扫描失败，请检查安装文件"); Tell(e.Message); }
        finally { Lock(false); }
    }
    void Change(string selected) {
        roots.ItemsSource=paths.ToArray(); roots.SelectedItem=selected;
        if(roots.SelectedIndex<0) roots.SelectedIndex=0;
        Directory.CreateDirectory(P.GetDirectoryName(config));
        File.WriteAllLines(config,paths.Except(standard,StringComparer.OrdinalIgnoreCase));
    }
    void Filter() {
        if(index==null)return;
        int n=index.games.Count(g=>g.packages.Length>0);
        C<TextBlock>("Summary").Text=String.Format("游戏原文件 {0} 个    ·    可打包 {1} 款    ·    可通过 USB 发送 {2} 款    |    Games 和 Converted 自动刷新",index.games.Sum(g=>g.inputs.Length),n,index.games.Count(g=>g.data.Any(d=>d.size>0)));
        var q=C<TextBox>("Search").Text.Trim();
        var previous=games.SelectedItem as Game;
        var items=index.games.Where(g=>(g.alias+" "+g.name+" "+g.id).IndexOf(q,StringComparison.OrdinalIgnoreCase)>=0).ToArray();
        C<TextBlock>("Count").Text="本地游戏库   "+items.Length;
        games.ItemsSource=items;
        games.SelectedItem=items.FirstOrDefault(g=>previous!=null && g.id==previous.id)??items.FirstOrDefault();
        Details();
    }
    void Details() {
        var g=games.SelectedItem as Game;
        var list=new List<string>();
        var s=new StringBuilder();
        C<TextBlock>("TitleText").Text=g==null?"添加已有游戏目录":g.name;
        if(g==null) s.Append("把 XCI 或 NSP 放入 Games，已转换的程序与游戏资源放入 Converted。两个目录都会自动刷新。\n\n点击「打开目录」查看当前文件夹，或通过「添加目录」引用旧游戏库。\n\n搜索无结果时请清空搜索框。");
        else {
            s.AppendLine(g.state+"    ·    "+(P.IsPathRooted(g.id)?"未标明 ID":g.id));
            foreach(var p in g.packages) {
                s.AppendLine((p.path.EndsWith(".module")?"\n永久程序库":Directory.Exists(p.path)?"\n独立模块":"\nIPA")+"   /   "+p.version+"    ·    着色器 "+p.chain);
                s.AppendLine(p.path); s.AppendLine(p.bundle); list.Add(p.path);
            }
            foreach(var d in g.data) {
                s.AppendLine("\n资源   /   "+(d.size/1073741824.0).ToString("0.00")+" GiB RomFS"+(d.dlc?"    + DLC":""));
                s.AppendLine(d.path); s.AppendLine(String.Join(", ",d.shaders)); list.Add(d.path);
            }
            if(g.data.Length==0 && g.packages.Length>0) s.AppendLine("\n未找到本地 romfs.img，可添加其他资源目录。此状态不代表设备上的数据缺失。");
            if(g.caches.Length>0) s.AppendLine("\n发现本地着色器缓存，未计入游戏资源。");
            list.AddRange(g.caches);
            foreach(var f in g.inputs) {s.AppendLine("\n原文件（仅按文件名识别）\n"+f);list.Add(f);}
            if(g.packages.Length>0) s.AppendLine("\n仅核对文件与清单，未验证设备运行情况。");
        }
        C<TextBox>("Detail").Text=s.ToString(); C<TextBox>("Detail").ScrollToHome();
        files.ItemsSource=list; files.SelectedIndex=0; Actions();
    }
    async Task Export() {
        var src=(string)files.SelectedItem;
        var dst=Pick("选择导出位置。IPA 原样复制，资源导出到 ns2ios\\games\\游戏 ID。已有文件不会被覆盖。");
        if(dst==null)return;
        Lock(true); Status("正在复制并校验，请等待完成…");
        try {
            var result=await Task.Run(()=>Run<Dictionary<string,string>>("--export",src,dst));
            if(result.ContainsKey("error")) throw new Exception(result["error"]);
            Status("导出完成，副本已校验"); Tell("已导出到\n"+result["path"]);
        } catch(Exception e) { Status("导出未完成"); Tell(e.Message); }
        finally {Lock(false);}
    }
    async Task Pack() {
        if(busy || paths.Count==0)return;
        bool guarded=C<CheckBox>("AutoDeploy").IsChecked==true;
        var args=new[]{guarded?"--protected-pack":"--pack"}.Concat(paths).ToArray();
        Lock(true);
        Status(guarded?"正在读取设备游戏库，并从历史 IPA 和永久库补齐旧程序…":"正在归档、合并并校验成品，仅生成 IPA…");
        try {
            var confirmed=new List<string>();
            BuildResult r=null;
            bool cancelled=false;
            for(int attempt=0;attempt<5;attempt++){
                var packArgs=args.Concat(confirmed.Select(n=>"--ignore-unknown="+n)).ToArray();
                r=await Task.Run(()=>Run<BuildResult>(packArgs));
                if(r.confirm==null || r.confirm.Length==0)break;
                var fresh=r.confirm.Where(x=>!confirmed.Contains(x,StringComparer.OrdinalIgnoreCase)).ToArray();
                if(fresh.Length==0)break;
                string ask="设备 ns2ios/games 下发现以下非标准目录，其中包含游戏资源：\n\n"+String.Join("\n",fresh)+
                    "\n\n管理器不会删除这些目录；是否忽略它们并继续保护标准游戏目录？\n\n选择「否」将停止打包和设备安装。";
                if(!Ask(ask)){
                    report="已取消：设备上存在非标准游戏目录，未打包也未安装。\n\n"+String.Join("\n",fresh);
                    Status("已取消：未处理非标准游戏目录");
                    SupportLog.Write("pack cancelled unknown folders");
                    cancelled=true;
                    break;
                }
                confirmed.AddRange(fresh);
            }
            if(!cancelled){
                if(!String.IsNullOrEmpty(r.error))throw new Exception(r.error);
                output=P.GetDirectoryName(r.path);
                var title=(r.cached?"内容没有变化，已复用上次成品":"已生成并校验 IPA")+"  ·  "+r.count+" 款游戏";
                report=title+"\n\n"+String.Join("\n",r.games)+"\n\n"+String.Join("\n",r.notes)+"\n\n"+r.path;
                index=await Task.Run(()=>Run<Index>(new[]{"--archive"}.Concat(args.Skip(1)).ToArray()));
                if(index.errors.Length>0 && guarded)throw new Exception("复查游戏库失败，禁止安装。\n"+String.Join("\n",index.errors.Take(4)));
                Filter(); Status(title);
                SupportLog.Write("pack success guarded="+guarded);
                if(guarded){
                    try{
                        string result=await Deploy(r.path,r.guard,confirmed);
                        SupportLog.Write("deployment complete");
                        report+="\n\n"+result;Status(result.Split('\n')[0]);
                    }catch(Exception e){
                        report+="\n\nIPA 已生成，设备更新未完成。\n"+e.Message;
                        SupportLog.Signal("deploy",e.Message,true);
                        Status("IPA 已生成，设备更新未完成。详见打包结果。");
                    }
                }
            }
        } catch(Exception e) {
            SupportLog.Signal("pack",e.Message,true);
            report=(guarded?"已阻止覆盖安装":"打包未完成")+"\n\n"+e.Message; Status(guarded?"游戏库保护已阻止安装，设备未改动":"打包未完成，原文件未覆盖");
        } finally { Lock(false); }
        Tell(report);
    }
    public Manager() {
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("Main.xaml"))
            w=(Window)XamlReader.Load(stream);
        w.Icon=AppIcon();
        roots=C<ComboBox>("Roots"); files=C<ComboBox>("Files"); games=C<ListBox>("Games");
        DeploymentUi();
        B("ImportHistory").Click+=async(o,e)=>await ImportHistory();
        B("Archive").Click+=(o,e)=>{
            var dir=P.Combine(home,@"Runtime\GameLibrary");
            Directory.CreateDirectory(dir);
            Process.Start("explorer.exe","\""+dir+"\"");
        };
        roots.SelectionChanged+=(o,e)=>Actions(); files.SelectionChanged+=(o,e)=>Actions();
        games.SelectionChanged+=(o,e)=>Details(); C<TextBox>("Search").TextChanged+=(o,e)=>Filter();
        B("Refresh").Click+=async(o,e)=>{await Scan();await CheckKeys();};
        B("KeyCheck").Click+=async(o,e)=>{
            if(busy || keyChecking) return;
            if(keyResult==null) await CheckKeys();
            if(keyResult==null) { Tell("密钥固件检测失败，请检查安装文件。"); return; }
            new KeyCheckWindow(this,keyResult).Show();
        };
        B("OpenRoot").Click+=(o,e)=>Process.Start("explorer.exe","\""+(string)roots.SelectedItem+"\"");
        B("Add").Click+=async(o,e)=>{
            var path=Pick("选择原工作目录或资源文件夹。只记录位置，不移动原文件。");
            if(path==null)return;
            if(!paths.Contains(path,StringComparer.OrdinalIgnoreCase)) paths.Add(path);
            Change(path); await Scan();
        };
        B("Forget").Click+=async(o,e)=>{paths.Remove((string)roots.SelectedItem);Change(null);await Scan();};
        B("Log").Click+=(o,e)=>Tell(index==null?"尚未完成扫描":index.Messages.Length==0?"未发现扫描错误。":String.Join("\n",index.Messages.Take(12)));
        B("Locate").Click+=(o,e)=>{
            string f=(string)files.SelectedItem;
            if(File.Exists(f)||Directory.Exists(f)) Process.Start("explorer.exe",(File.Exists(f)?"/select,":"")+"\""+f+"\"");
            else Tell("路径已失效，请重新扫描。");
        };
        B("Copy").Click+=(o,e)=>{Clipboard.SetText((string)files.SelectedItem);Status("已复制路径");};
        B("Export").Click+=async(o,e)=>await Export();
        B("Diagnostics").Click+=(o,e)=>SupportLog.Export(w);
        B("Packer").Click+=async(o,e)=>await Pack();
        B("Send").Click+=(o,e)=>SendResources();
        B("Convert").Click+=async(o,e)=>{
            if(busy || paths.Count==0) return;
            var cw=new ConvertWindow(this,paths.ToArray());
            cw.Show();
            if(!cw.converted) return;
            bool under=paths.Any(r=>Under(r,cw.convertedOut));
            if(!under){
                if(Ask("转换完成，但输出目录不在扫描范围内：\n\n"+cw.convertedOut+"\n\n是否把输出目录加入扫描列表，以便管理器收录并打包？")) {
                    if(!paths.Contains(cw.convertedOut,StringComparer.OrdinalIgnoreCase)) paths.Add(cw.convertedOut);
                    Change(cw.convertedOut);
                } else cw.pack=false;
            }
            output=P.Combine(paths[0],"NS2iOS-Output");
            await Scan();
            if(cw.pack) await Pack();
        };
        B("Report").Click+=(o,e)=>Tell(report);
        B("Output").Click+=(o,e)=>Process.Start("explorer.exe","\""+output+"\"");
        w.Closing+=(o,e)=>{if(busy){e.Cancel=true;Status("请等待当前操作完成后关闭。");}};
        w.Loaded+=async(o,e)=>{
            if(File.Exists(config)) paths.AddRange(File.ReadAllLines(config).Where(x=>x.Length>0 && !x.Contains("\"") && P.IsPathRooted(x)));
            foreach(var dir in standard.Reverse()){
                Directory.CreateDirectory(dir);
                paths.RemoveAll(x=>String.Equals(x.TrimEnd('\\'),dir,StringComparison.OrdinalIgnoreCase));
                paths.Insert(0,dir);
            }
            roots.ItemsSource=paths.ToArray();roots.SelectedIndex=1;
            Watch();WatchKeys();await Scan();await CheckKeys();
        };
    }
    [STAThread] public static int Main(string[] args) {
        try {
            var app=new Application();
            SupportLog.Start();
            app.DispatcherUnhandledException+=(o,e)=>{SupportLog.Signal("ui",e.Exception.ToString(),true);MessageBox.Show(e.Exception.Message);e.Handled=true;};
            var m=new Manager();
            if(args.Length>=2 && args[0]=="--check"){
                m.paths.Add(args[1]);m.roots.ItemsSource=m.paths;m.roots.SelectedIndex=0;
                m.output=P.Combine(args[1],"NS2iOS-Output");
                m.index=Run<Index>(args[1]);m.Filter();
                foreach(var g in m.index.games)m.games.SelectedItem=g;
                if(args.Length==3){
                    m.games.SelectedIndex=1;
                    m.Status("运行环境正常    ·    1 个扫描目录    ·    "+m.index.count+" 个游戏 IPA    ·    "+m.index.errors.Length+" 条扫描提示");
                    var panel=(FrameworkElement)m.w.Content;
                    panel.Measure(new Size(1040,660));panel.Arrange(new Rect(0,0,1040,660)); panel.UpdateLayout();
                    var bmp=new System.Windows.Media.Imaging.RenderTargetBitmap(1040,660,96,96,System.Windows.Media.PixelFormats.Pbgra32);
                    bmp.Render(panel);
                    var enc=new System.Windows.Media.Imaging.PngBitmapEncoder();
                    enc.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(bmp));
                    using(var file=File.Create(args[2]))enc.Save(file);
                }
                return m.games.Items.Count==m.index.games.Length && m.index.errors.Length==0 ? 0:2;
            }
            return app.Run(m.w);
        }catch(Exception e){if(args.Length==0)MessageBox.Show(e.Message);else Console.Error.WriteLine(e);return 1;}
    }
}

public class ConvertWindow {
    static readonly string cfg=P.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"NS2iOSManager","convert.txt");
    static readonly Regex StageRe=new Regex(@"\[stage\]\s+(\d+)\s+(\w+)",RegexOptions.Compiled);
    static readonly System.Windows.Media.Brush Good=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0x12,0x65,0x5C));
    static readonly System.Windows.Media.Brush Bad=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0xB3,0x26,0x1E));
    static readonly System.Windows.Media.Brush Warn=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0x8A,0x5A,0x00));
    static readonly System.Windows.Media.Brush Teal=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0x08,0x7D,0x71));
    static readonly System.Windows.Media.Brush CancelBrush=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0xB5,0x47,0x3A));
    Manager owner; string[] roots; Window w;
    TextBox game,keys,outDir,log;
    JobMonitor job;
    readonly System.Windows.Threading.DispatcherTimer timer=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromSeconds(1)};
    ProgressBar progress; TextBlock engine,status,stage;
    CheckBox keepWork,force,noShaders,allowDamaged,skipOodle,packAfter;
    Button start,close;
    bool busy,cancelled,engineOk; Process proc; string resultPath; int engineSeq;
    public bool converted,pack; public string convertedName,convertedOut,convertedData;
    T C<T>(string key) where T:class { return (T)w.FindName(key); }

    public ConvertWindow(Manager owner,string[] roots) {
        this.owner=owner; this.roots=roots;
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("Convert.xaml"))
            w=(Window)XamlReader.Load(stream);
        w.Icon=Manager.AppIcon();
        w.Owner=owner.w;
        game=C<TextBox>("Game"); keys=C<TextBox>("Keys"); outDir=C<TextBox>("Out"); log=C<TextBox>("Log");
        progress=C<ProgressBar>("Progress"); engine=C<TextBlock>("Engine"); status=C<TextBlock>("Status"); stage=C<TextBlock>("Stage");
        keepWork=C<CheckBox>("KeepWork"); force=C<CheckBox>("Force"); noShaders=C<CheckBox>("NoShaders");
        allowDamaged=C<CheckBox>("AllowDamaged"); skipOodle=C<CheckBox>("SkipOodle"); packAfter=C<CheckBox>("PackAfter");
        start=C<Button>("Start"); close=C<Button>("Close");
        LoadConfig();
        if(outDir.Text.Trim().Length==0 && roots.Length>0) outDir.Text=roots[0];
        if(keys.Text.Trim().Length==0) {
            try {
                var kd=P.Combine(Manager.home,"Keys-Firmware");
                if(Directory.Exists(kd)) {
                    var k=Directory.GetFiles(kd,"prod.keys",SearchOption.AllDirectories).OrderBy(x=>x.Length).FirstOrDefault();
                    if(k!=null) keys.Text=k;
                }
            } catch {}
        }
        if(keys.Text.Trim().Length==0) {
            foreach(var r in roots) { var k=P.Combine(r,"prod.keys"); if(File.Exists(k)){ keys.Text=k; break; } }
        }
        if(game.Text.Trim().Length==0 && roots.Length>0) {
            try {
                var hits=Directory.GetFiles(roots[0]).Where(f=>f.EndsWith(".xci",StringComparison.OrdinalIgnoreCase)||f.EndsWith(".nsp",StringComparison.OrdinalIgnoreCase)).ToArray();
                if(hits.Length==1) game.Text=hits[0];
            } catch {}
        }
        C<Button>("PickGameDir").Click+=(o,e)=>{var p=PickFolder("选择放有该游戏 XCI/NSP 的文件夹",game.Text);if(p!=null){game.Text=p;SaveConfig();}};
        C<Button>("PickGameFile").Click+=(o,e)=>{var p=PickFile("选择游戏镜像","Switch 游戏镜像 (*.xci;*.nsp)|*.xci;*.nsp|所有文件 (*.*)|*.*",game.Text.Trim().Length>0?game.Text:outDir.Text);if(p!=null){game.Text=p;SaveConfig();}};
        C<Button>("PickKeys").Click+=(o,e)=>{var p=PickFile("选择你自己准备的 prod.keys","密钥文件 (*.keys)|*.keys|所有文件 (*.*)|*.*",keys.Text.Trim().Length>0?keys.Text:outDir.Text);if(p!=null){keys.Text=p;SaveConfig();}};
        C<Button>("PickOut").Click+=(o,e)=>{var p=PickFolder("选择转换输出目录",outDir.Text);if(p!=null){outDir.Text=p;SaveConfig();}};
        C<Button>("Diagnostics").Click+=(o,e)=>{if(job!=null && busy){job.Poll(true);job.Summary();}SupportLog.Export(w);};
        timer.Tick+=(o,e)=>Tick();
        game.LostFocus+=(o,e)=>Hint();
        game.TextChanged+=(o,e)=>{if(!busy && (File.Exists(game.Text)||Directory.Exists(game.Text)))Hint();};
        force.Click+=(o,e)=>Hint();
        start.Click+=(o,e)=>{if(busy)Cancel();else Begin();};
        close.Click+=(o,e)=>{if(busy)Cancel();else w.Close();};
        w.Closing+=(o,e)=>{if(busy){e.Cancel=true;Cancel();}else{SaveConfig();engineSeq++;}};
        w.Loaded+=(o,e)=>{DetectEngine();Hint();};
        Refresh();
    }
    public void Show() { w.ShowDialog(); }

    void LoadConfig() {
        try {
            if(!File.Exists(cfg)) return;
            var l=File.ReadAllLines(cfg,Encoding.UTF8);
            if(l.Length>0 && l[0].Trim().Length>0 && (Directory.Exists(l[0]) || File.Exists(l[0]))) game.Text=l[0];
            if(l.Length>1 && l[1].Trim().Length>0 && File.Exists(l[1])) keys.Text=l[1];
            if(l.Length>2 && l[2].Trim().Length>0) outDir.Text=l[2];
            if(l.Length>3) keepWork.IsChecked=l[3]=="1";
            if(l.Length>4) force.IsChecked=l[4]=="1";
            if(l.Length>5) noShaders.IsChecked=l[5]=="1";
            if(l.Length>6) allowDamaged.IsChecked=l[6]=="1";
            if(l.Length>7) skipOodle.IsChecked=l[7]=="1";
            if(l.Length>8) packAfter.IsChecked=l[8]=="1";
        } catch {}
    }
    void SaveConfig() {
        try {
            Directory.CreateDirectory(P.GetDirectoryName(cfg));
            File.WriteAllLines(cfg,new[]{
                game.Text.Trim(),keys.Text.Trim(),outDir.Text.Trim(),
                keepWork.IsChecked==true?"1":"0",force.IsChecked==true?"1":"0",
                noShaders.IsChecked==true?"1":"0",allowDamaged.IsChecked==true?"1":"0",
                skipOodle.IsChecked==true?"1":"0",packAfter.IsChecked==true?"1":"0"},Encoding.UTF8);
        } catch {}
    }
    void Tell(string msg) { MessageBox.Show(w,msg,"NS2iOS Manager",MessageBoxButton.OK,MessageBoxImage.Warning); }
    string PickFolder(string title,string initial) {
        using(var d=new Forms.FolderBrowserDialog{Description=title,ShowNewFolderButton=true}) {
            try { if(!String.IsNullOrEmpty(initial) && Directory.Exists(initial)) d.SelectedPath=initial; } catch {}
            return d.ShowDialog()==Forms.DialogResult.OK ? d.SelectedPath:null;
        }
    }
    string PickFile(string title,string filter,string initial) {
        using(var d=new Forms.OpenFileDialog{Title=title,Filter=filter,CheckFileExists=true}) {
            try {
                if(!String.IsNullOrEmpty(initial)) {
                    var dir=Directory.Exists(initial)?initial:P.GetDirectoryName(initial);
                    if(!String.IsNullOrEmpty(dir) && Directory.Exists(dir)) d.InitialDirectory=dir;
                }
            } catch {}
            return d.ShowDialog()==Forms.DialogResult.OK ? d.FileName:null;
        }
    }
    void DetectEngine() {
        int seq=++engineSeq;
        var args=new List<string>{"--engine"}; args.AddRange(roots);
        engineOk=false; engine.Text="正在检测本地转换引擎…"; engine.Foreground=Warn;
        Refresh();
        Task.Run(()=>{
            Dictionary<string,string> r=null; string err=null;
            try { r=Manager.RunScript<Dictionary<string,string>>("convert.py",args.ToArray()); }
            catch(Exception ex) { err=ex.Message; }
            w.Dispatcher.BeginInvoke(new Action(()=>{
                if(seq!=engineSeq) return;
                if(err!=null) { engine.Text="无法检测转换引擎："+err; engine.Foreground=Bad; engineOk=false; }
                else if(r!=null && r.ContainsKey("error")) { engine.Text=r["error"]; engine.Foreground=Bad; engineOk=false; }
                else if(r!=null) {
                    engine.Text="转换引擎："+r["version"]+"  ·  "+r["base"]; engine.Foreground=Good; engineOk=true;
                    engine.ToolTip="应用壳："+r["shell"]+"\n脚本："+r["source"]+"\n工具："+r["tools"];
                }
                Refresh();
            }));
        });
    }
    void Refresh() {
        start.IsEnabled=busy || engineOk;
        start.Content=busy?"取消转换":CanRetry()?"重试并复用缓存":"开始转换";
        start.Background=busy?CancelBrush:Teal;
        close.IsEnabled=!busy;
        close.Content=(!busy && converted && pack)?"完成并开始打包":"关闭";
        foreach(var c in new Control[]{game,keys,outDir,keepWork,force,noShaders,allowDamaged,skipOodle,packAfter,
            C<Button>("PickGameDir"),C<Button>("PickGameFile"),C<Button>("PickKeys"),C<Button>("PickOut")}) c.IsEnabled=!busy;
    }
    bool CanRetry(){return force.IsChecked!=true && JobMonitor.Previous(game.Text.Trim())>0;}
    void Hint(){
        if(busy)return;
        int previous=JobMonitor.Previous(game.Text.Trim());
        start.Content=CanRetry()?"重试并复用缓存":"开始转换";
        stage.Text=previous==0?"":"上次停在第 "+previous+"/6 步。"+(force.IsChecked==true?"已选择重新计算。":"重试时检查已有缓存，未完成的部分会重新计算。");
    }
    void Tick(){
        if(!busy || job==null || cancelled)return;
        job.Poll();
        C<TextBlock>("Activity").Text=job.Activity;
        if(job.Stage==3 && job.HasFeed){
            stage.Text="3/6  "+job.Detail;
            var bar=C<ProgressBar>("SubProgress");
            bar.Visibility=Visibility.Visible;
            bar.IsIndeterminate=job.Fraction<0;
            bar.Value=Math.Max(0,job.Fraction);
        }
    }
    void Append(string line) {
        SupportLog.Signal("job",line);
        if(log.Text.Length>200000)log.Text=log.Text.Substring(100000);
        if(job!=null && busy && !cancelled){
            job.Observe(line);
            if(line.Contains("reused from the cache") && !line.Contains("not reused")){
                SupportLog.Write("cache hit stage="+job.Stage);
                status.Text="已复用通过检查的缓存";
            }
            if(line.Contains("splitting the shaders"))stage.Text="3/6  正在拆分着色器";
            if(line.Contains("translating shaders to Metal"))stage.Text="3/6  正在准备着色器翻译";
        }
        log.AppendText(line+"\n");
        log.ScrollToEnd();
        var m=StageRe.Match(line);
        if(m.Success) {
            int n;
            if(int.TryParse(m.Groups[1].Value,out n)) {
                progress.Visibility=Visibility.Visible;
                progress.Value=Math.Max(0,Math.Min(5,n-1));
                var what=StageName(m.Groups[2].Value);
                if(job!=null)job.At(n,what);
                C<ProgressBar>("SubProgress").Visibility=Visibility.Collapsed;
                if(what.Length>0) stage.Text=what;
            }
        }
    }
    static string StageName(string name) {
        switch(name) {
            case "extract": return "1/6  解密并提取游戏文件…";
            case "rewrite": return "2/6  改写游戏程序…";
            case "shaders": return "3/6  拆解并翻译着色器（可能较久）…";
            case "guest": return "4/6  生成游戏程序模块…";
            case "assemble": return "5/6  组装游戏数据…";
            case "library": return "6/6  写入本地游戏库与资源目录…";
            case "pack": return "打包 IPA…";
            default: return "";
        }
    }
    void Begin() {
        string g=game.Text.Trim(), k=keys.Text.Trim(), o=outDir.Text.Trim();
        if(g.Length==0) { Tell("请选择游戏文件夹或 XCI/NSP 文件。"); return; }
        if(!Directory.Exists(g)) {
            if(!File.Exists(g)) { Tell("找不到游戏文件或文件夹：\n"+g); return; }
            if(!g.EndsWith(".xci",StringComparison.OrdinalIgnoreCase) && !g.EndsWith(".nsp",StringComparison.OrdinalIgnoreCase)) {
                Tell("请选择 .xci / .nsp 文件，或包含游戏文件的文件夹。"); return;
            }
        }
        if(k.Length==0 || !File.Exists(k)) { Tell("请选择你自己准备的 prod.keys 文件。"); return; }
        if(o.Length==0) { Tell("请选择输出目录。"); return; }
        if(File.Exists(o)) { Tell("输出路径是一个文件，请重新选择目录。"); return; }
        try { Directory.CreateDirectory(o); } catch(Exception e) { Tell("无法创建输出目录：\n"+e.Message); return; }
        SaveConfig();
        resultPath=P.Combine(P.GetTempPath(),"ns2ios-convert-"+Guid.NewGuid().ToString("N")+".json");
        try { if(File.Exists(resultPath)) File.Delete(resultPath); } catch {}
        var a=new List<string>{"--convert",g,"--keys",k,"--out",o,"--result",resultPath};
        if(keepWork.IsChecked==true) a.Add("--keep-work");
        if(force.IsChecked==true) a.Add("--force");
        if(noShaders.IsChecked==true) a.Add("--no-shaders");
        if(allowDamaged.IsChecked==true) a.Add("--allow-damaged");
        if(skipOodle.IsChecked==true) a.Add("--skip-oodle-check");
        foreach(var r in roots) { a.Add("--root"); a.Add(r); }
        converted=false; pack=false; convertedName=""; convertedOut=""; convertedData="";
        log.Clear(); cancelled=false;
        job=new JobMonitor(g);
        SupportLog.Write("options keep="+keepWork.IsChecked+" force="+force.IsChecked+" packAfter="+packAfter.IsChecked);
        C<TextBlock>("Activity").Text="";
        C<ProgressBar>("SubProgress").Visibility=Visibility.Collapsed;
        if(CanRetry())Append("[管理器] 检查上次任务的缓存。可用结果由引擎校验后复用。");
        progress.Value=0; progress.Visibility=Visibility.Visible; stage.Text="启动转换…";
        status.Text="正在转换，请勿关闭窗口或拔出磁盘…";
        busy=true; Refresh();
        try {
            var p=new Process{StartInfo=Manager.Python("convert.py",a.ToArray())};
            p.StartInfo.EnvironmentVariables["DMSH_PROGRESS"]=job.Feed;
            timer.Start();
            p.OutputDataReceived+=(s,e)=>{ if(e.Data!=null) w.Dispatcher.BeginInvoke(new Action(()=>Append(e.Data))); };
            p.ErrorDataReceived+=(s,e)=>{ if(e.Data!=null) w.Dispatcher.BeginInvoke(new Action(()=>Append(e.Data))); };
            proc=p;
            p.Start();
            p.BeginOutputReadLine(); p.BeginErrorReadLine();
            Task.Run(()=>{ p.WaitForExit(); int code=p.ExitCode; w.Dispatcher.BeginInvoke(new Action(()=>Finish(code))); });
        } catch(Exception e) {
            timer.Stop();job.End(false,-1,false);
            busy=false; proc=null; progress.Visibility=Visibility.Hidden; stage.Text=""; status.Text="无法启动转换";
            Append("[管理器] 无法启动转换："+e.Message); Refresh();
            MessageBox.Show(w,"无法启动转换：\n"+e.Message,"NS2iOS Manager",MessageBoxButton.OK,MessageBoxImage.Error);
        }
    }
    void Cancel() {
        if(!busy || proc==null) return;
        try { if(proc.HasExited) return; } catch {}
        cancelled=true;
        status.Text="正在取消转换…"; stage.Text="正在停止转换进程…";
        try {
            var k=Process.Start(new ProcessStartInfo("taskkill","/T /F /PID "+proc.Id){UseShellExecute=false,CreateNoWindow=true});
            if(k!=null) k.WaitForExit(5000);
        } catch {
            try { proc.Kill(); } catch {}
        }
    }
    void Finish(int code) {
        if(!busy) return;
        busy=false; proc=null;
        Dictionary<string,string> r=null;
        try {
            if(File.Exists(resultPath)) r=new JavaScriptSerializer{MaxJsonLength=16*1024*1024}.Deserialize<Dictionary<string,string>>(File.ReadAllText(resultPath,Encoding.UTF8));
        } catch {}
        try { if(File.Exists(resultPath)) File.Delete(resultPath); } catch {}
        bool ok=code==0 && r!=null && r.ContainsKey("ok") && r["ok"]=="true";
        timer.Stop();
        job.End(ok,code,cancelled);
        C<TextBlock>("Activity").Text="用时 "+job.Elapsed;
        C<ProgressBar>("SubProgress").Visibility=Visibility.Collapsed;
        if(ok) {
            converted=true;
            convertedName=r.ContainsKey("name")?r["name"]:"";
            convertedOut=outDir.Text.Trim();
            convertedData=r.ContainsKey("data")?r["data"]:"";
            pack=packAfter.IsChecked==true;
            progress.Value=6; stage.Text="转换完成";
            status.Text="转换完成  ·  "+(convertedName.Length>0?convertedName:r["title_id"])+" 已写入本地游戏库";
            Append("[管理器] 转换完成。程序已写入 "+r["library"]+"，资源位于 "+r["data"]+"。");
            if(pack) Append("[管理器] 关闭本窗口后将自动重新扫描并增量打包 ns2ios.ipa。");
        } else if(cancelled) {
            converted=false; pack=false; convertedName=""; convertedOut=""; convertedData="";
            stage.Text="已取消"; status.Text="转换已取消";
            Append("[管理器] 已取消转换。中间文件（如有）保留在游戏目录的 <Title ID>_pack 中，下次转换可复用。");
        } else {
            string err=r!=null && r.ContainsKey("error") && r["error"].Length>0 ? r["error"] : ("转换失败（退出码 "+code+"）");
            converted=false; pack=false; convertedName=""; convertedOut=""; convertedData="";
            stage.Text="未完成"; status.Text="转换失败，请查看日志";
            Append("[管理器] 转换失败："+err.Replace("\n"," "));
            if(r!=null && r.ContainsKey("logs") && Directory.Exists(r["logs"])) Append("[管理器] 详细日志保留在："+r["logs"]);
            Refresh();
            MessageBox.Show(w,err.Length>1200?err.Substring(0,1200)+"…":err,"NS2iOS Manager",MessageBoxButton.OK,MessageBoxImage.Error);
            return;
        }
        Refresh();
    }
}

public class KeyCheckWindow {
    Manager owner; Window w;
    TextBlock state,headline; TextBox detail; Button recheck,openDir,close;
    static readonly System.Windows.Media.Brush Good=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0x12,0x65,0x5C));
    static readonly System.Windows.Media.Brush Bad=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0xB3,0x26,0x1E));
    static readonly System.Windows.Media.Brush Warn=new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(0x8A,0x5A,0x00));
    T C<T>(string key) where T:class { return (T)w.FindName(key); }
    public KeyCheckWindow(Manager owner,Dictionary<string,string> result) {
        this.owner=owner;
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("KeyCheck.xaml"))
            w=(Window)XamlReader.Load(stream);
        w.Icon=Manager.AppIcon();
        w.Owner=owner.w;
        state=C<TextBlock>("State"); headline=C<TextBlock>("Headline"); detail=C<TextBox>("Detail");
        recheck=C<Button>("Recheck"); openDir=C<Button>("OpenDir"); close=C<Button>("Close");
        openDir.Click+=(o,e)=>{
            try { Directory.CreateDirectory(owner.KeysDir); Process.Start("explorer.exe","\""+owner.KeysDir+"\""); } catch {}
        };
        close.Click+=(o,e)=>w.Close();
        recheck.Click+=async(o,e)=>{
            recheck.IsEnabled=false; state.Text="正在重新检测…";
            try { await owner.RecheckKeys(); } finally { ShowResult(owner.KeyResult); recheck.IsEnabled=true; }
        };
        ShowResult(result);
    }
    public void Show() { w.ShowDialog(); }
    public void ShowResult(Dictionary<string,string> r) {
        if(r==null) {
            headline.Text="检测失败"; headline.Foreground=Bad;
            state.Text="失败"; state.Foreground=Bad;
            detail.Text="无法运行密钥固件检测，请检查安装目录是否完整。";
            return;
        }
        string summary=r.ContainsKey("summary")?r["summary"]:"";
        string text=r.ContainsKey("detail")?r["detail"]:"";
        if(r.ContainsKey("error") && r["error"].Length>0) text="检测出错：\n"+r["error"]+(text.Length>0?"\n\n"+text:"");
        bool ready=r.ContainsKey("ready") && r["ready"]=="true";
        bool keysOk=r.ContainsKey("prod_state") && r["prod_state"]=="ok";
        var brush=ready?Good:(keysOk?Warn:Bad);
        state.Text=ready?"校验通过":(keysOk?"部分可用":"不可用"); state.Foreground=brush;
        headline.Text=summary.Length>0?summary:(ready?"解密文件齐全":"密钥固件检测完成"); headline.Foreground=brush;
        detail.Text=text; detail.ScrollToHome();
    }
}
