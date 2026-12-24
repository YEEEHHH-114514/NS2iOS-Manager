using System;
using System.IO;
using System.Diagnostics;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows;
using System.Web.Script.Serialization;
using System.Collections.Generic;

// Only predefined event names, numeric counters and recognized error types are persisted.
public static class SupportLog {
    internal static readonly string Store=FindStore();
    static string FindStore(){
        foreach(var root in new[]{Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),Path.GetTempPath()})try{
            if(String.IsNullOrWhiteSpace(root))continue;
            var path=Path.Combine(root,"NS2iOSManager","Diagnostics");
            Directory.CreateDirectory(path);
            using(new FileStream(Path.Combine(path,Guid.NewGuid().ToString("N")),FileMode.CreateNew,FileAccess.Write,FileShare.None,128,FileOptions.DeleteOnClose)){}
            return path;
        }catch{}
        return Path.Combine(Path.GetTempPath(),"NS2iOSManager","Diagnostics");
    }
    static readonly string folder=Store;
    static readonly string file=Path.Combine(folder,"events.txt");
    static readonly object gate=new object();
    static readonly string[] signals={"ImportError","ModuleNotFoundError","FileNotFoundError","PermissionError","MemoryError","OSError","AssertionError","RuntimeError","UnicodeDecodeError","TimeoutError","BrokenProcessPool","BadZipFile","python314.dll","python315.dll","Could not find the platform standard library","c1_guard.py","cb_extent.py","dmsh_build.py","patch_nso.py","FileNotFoundException","IOException","UnauthorizedAccessException","Access is denied","拒绝访问","校验","空间不足","设备","连接中断","暂停","冲突","缺少","不匹配","未找到","已阻止","断开","签名"};
    static readonly Regex codes=new Regex(@"\b(?:WinError|Errno|exit) \d{1,6}\b|[a-zA-Z_]{1,50}\.py[""'], line [0-9]{1,6}");
    internal static void Write(string eventText) {
        try { lock(gate) {
            Directory.CreateDirectory(folder);
            if(File.Exists(file) && new FileInfo(file).Length>256*1024){
                File.Delete(file+".old"); File.Move(file,file+".old");
            }
            File.AppendAllText(file,DateTime.UtcNow.ToString("yyyy-MM-dd HH:mm:ss'Z' ")+eventText+Environment.NewLine,Encoding.UTF8);
        }} catch {}
    }
    internal static void Signal(string area,string raw,bool failure=false) {
        raw=raw??"";
        var fields=signals.Where(s=>raw.IndexOf(s,StringComparison.OrdinalIgnoreCase)>=0).ToList();
        foreach(Match m in codes.Matches(raw)) {
            var part=m.Value;
            if(part.Contains(".py")) {
                if(!new[]{"c1_guard.py","cb_extent.py","dmsh_build.py","patch_nso.py","library.py","vault.py","pack.py","usb_transfer.py","deploy.py","convert.py","nxn_pack.py"}.Contains(part.Split('"','\'')[0]))continue;
            }
            fields.Add(part);
            if(fields.Count>=12)break;
        }
        if(failure || fields.Count>0)Write(area+(failure?" failed ":" ")+String.Join(" ",fields));
    }
    internal static void Start() {
        int build=0;
        try{Int32.TryParse(Convert.ToString(Microsoft.Win32.Registry.GetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion","CurrentBuildNumber",null)),out build);}catch{}
        Write("session version="+typeof(SupportLog).Assembly.GetName().Version+" windowsBuild="+build+" os64="+Environment.Is64BitOperatingSystem+" cpu="+Environment.ProcessorCount+" clr="+Environment.Version+" externalPythonPath="+(!String.IsNullOrEmpty(Environment.GetEnvironmentVariable("PYTHONPATH")))+" temporaryStorage="+folder.StartsWith(Path.GetTempPath(),StringComparison.OrdinalIgnoreCase));
        try{
            var runtime=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"Runtime");
            var python=FileVersionInfo.GetVersionInfo(Path.Combine(runtime,"python.exe"));
            Write("python="+python.FileMajorPart+"."+python.FileMinorPart+"."+python.FileBuildPart+" freeGiB="+(new DriveInfo(Path.GetPathRoot(runtime)).AvailableFreeSpace>>30));
        }catch{}
    }
    public static void Export(Window owner) {
        var dialog=new Microsoft.Win32.SaveFileDialog{FileName="NS2iOS-diagnostics-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+".txt",Filter="诊断记录 (*.txt)|*.txt",Title="导出诊断记录（不含路径、账号、密钥或原始日志）"};
        if(dialog.ShowDialog(owner)!=true)return;
        try {
            lock(gate) {
                if(!File.Exists(file))throw new IOException("本机没有可读取的诊断记录。");
                if(new[]{file,file+".old"}.Contains(dialog.FileName,StringComparer.OrdinalIgnoreCase))throw new IOException("请选择其他保存位置。");
                File.WriteAllText(dialog.FileName,"NS2iOS Manager | UTC | local diagnostics\r\n"+(File.Exists(file+".old")?File.ReadAllText(file+".old"):"")+File.ReadAllText(file),Encoding.UTF8);
            }
            MessageBox.Show(owner,"已导出诊断记录。可先用记事本查看，再手动分享。","NS2iOS Manager");
        } catch(Exception ex){ MessageBox.Show(owner,ex.Message,"导出失败"); }
    }
}

public class JobMonitor {
    static readonly string dir=Path.Combine(SupportLog.Store,"Tasks");
    static readonly Dictionary<string,string> names=new Dictionary<string,string>{
        {"cache check","检查着色器缓存"},{"compiling","翻译着色器"},{"compiling RT library","生成 RT 库"},{"compiling mesh libraries","生成网格库"},
        {"writing the library image","写入着色器库"},{"writing the iOS library image","写入 iOS 库"},{"writing the Mac library image","写入 Mac 库"},
        {"c1 guard","检查常量读取范围"},{"uniform read extents","检查缓冲区读取范围"}};
    readonly Stopwatch clock=Stopwatch.StartNew();
    readonly string state;
    public readonly string Feed=Path.Combine(Path.GetTempPath(),"ns2ios-progress-"+Guid.NewGuid().ToString("N")+".json");
    public int Stage;
    public string Detail="";
    public double Fraction=-1;
    string step="",last="";
    long changed,reported=-30;
    public bool HasFeed;
    public string Elapsed { get { return ((int)clock.Elapsed.TotalHours).ToString("00")+clock.Elapsed.ToString(@"\:mm\:ss"); } }
    static string Marker(string input) {
        var p=Path.GetFullPath(input).TrimEnd('\\').ToUpperInvariant();
        if(File.Exists(input)) {
            var f=new FileInfo(input); p+="|"+f.Length+"|"+f.LastWriteTimeUtc.Ticks;
        } else if(!Directory.Exists(input))return null;
        using(var sha=System.Security.Cryptography.SHA256.Create())
            return Path.Combine(dir,BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(p))).Replace("-","")+".txt");
    }
    public static int Previous(string input) {
        try {
            if(String.IsNullOrWhiteSpace(input))return 0;
            string path=Marker(input);
            int n;
            if(path!=null && File.Exists(path) && Int32.TryParse(File.ReadAllText(path),out n))return n>=1&&n<=6?n:0;
            // A legacy run has no marker. Only offer a hint for a single matching
            // working directory and an incomplete log, never skip work from this.
            if(path==null)return 0;
            string root=File.Exists(input)?Path.GetDirectoryName(Path.GetFullPath(input)):input;
            var match=File.Exists(input)?Regex.Match(Path.GetFileName(input),@"(?i)(?<![0-9a-f])[0-9a-f]{16}(?![0-9a-f])"):Match.Empty;
            var folders=Directory.EnumerateDirectories(root,"*_pack").Where(d=>Regex.IsMatch(Path.GetFileName(d),@"^[0-9a-fA-F]{16}_pack$") &&
                (!match.Success || Path.GetFileName(d).StartsWith(match.Value,StringComparison.OrdinalIgnoreCase))).Take(2).ToArray();
            if(folders.Length!=1)return 0;
            string work=folders[0];
            if(!Directory.Exists(Path.Combine(work,"shader")) && !Directory.Exists(Path.Combine(work,"build")))return 0;
            string tail=Tail(Path.Combine(work,"logs","steps.log"));
            if(File.Exists(input) && !match.Success && tail.IndexOf(Path.GetFileName(input),StringComparison.OrdinalIgnoreCase)<0)return 0;
            var stages=Regex.Matches(tail,@"\[stage\]\s+([1-6])\s+");
            if(stages.Count>0){
                n=Int32.Parse(stages[stages.Count-1].Groups[1].Value);
                if(n<5)return n;
            }
        }catch{}
        return 0;
    }
    static string Tail(string path) {
        using(var s=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)){
            s.Position=Math.Max(0,s.Length-32768);
            using(var r=new StreamReader(s))return r.ReadToEnd();
        }
    }
    string logs;
    public void Observe(string line){
        var m=Regex.Match(line,@"^(?:\[\d\d:\d\d:\d\d\]\s+)?work folder:\s+(.+)$");
        if(m.Success && Regex.IsMatch(m.Groups[1].Value,@"^[A-Za-z]:\\.*\\[0-9a-fA-F]{16}_pack[\\/]?$"))
            logs=Path.Combine(m.Groups[1].Value,"logs");
    }
    public void Summary() {
        if(logs==null)return;
        foreach(var name in new[]{"steps.log","shaders.log","shader_split.log","rewrite_main.log"})try{
            var f=new FileInfo(Path.Combine(logs,name));
            if(!f.Exists || (f.Attributes & FileAttributes.ReparsePoint)!=0)continue;
            SupportLog.Write(name+" bytes="+f.Length+" modified="+f.LastWriteTimeUtc.ToString("s")+"Z");
            SupportLog.Signal(name,Tail(f.FullName));
        }catch{}
    }
    public JobMonitor(string input) {
        try{ state=Marker(input); }catch{}
        SupportLog.Write("job start previous_stage="+Previous(input));
    }
    public void At(int n,string label) {
        if(n<1||n>6)return;
        Stage=n; Detail=label; Fraction=-1; step=""; HasFeed=false;
        changed=(long)clock.Elapsed.TotalSeconds;
        SupportLog.Write("stage="+n+" seconds="+changed);
        try{ if(state!=null){Directory.CreateDirectory(dir); File.WriteAllText(state,n.ToString());} }catch{}
    }
    public class Sample { public string step{get;set;} public long? done{get;set;} public long? total{get;set;} public long? cached{get;set;} }
    public void Poll(bool snapshot=false){
        long now=(long)clock.Elapsed.TotalSeconds;
        if(Stage==3)try{
            if(File.Exists(Feed) && new FileInfo(Feed).Length<8192){
                string text;
                using(var stream=new FileStream(Feed,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
                using(var reader=new StreamReader(stream))text=reader.ReadToEnd();
                var x=new JavaScriptSerializer().Deserialize<Sample>(text);
                string label;
                if(x!=null && x.step!=null && names.TryGetValue(x.step,out label)){
                    bool transition=step!=x.step; step=x.step; HasFeed=true;
                    Fraction=-1; Detail=label;
                    if(x.total>0 && x.done>=0 && x.done<=x.total){
                        Fraction=(double)x.done.Value/x.total.Value;
                        Detail+="  "+x.done+"/"+x.total+"  "+Fraction.ToString("P1");
                        if(x.cached>0)Detail+="  缓存 "+x.cached;
                    }
                    if(last!=Detail){last=Detail;changed=now;}
                    if(transition)reported=-30;
                }
            }
        }catch{}
        if(snapshot || now-reported>=30){
            SupportLog.Write("heartbeat stage="+Stage+" step="+step+" seconds="+now+" unchanged="+(now-changed)+(HasFeed?" "+Detail:""));
            reported=now;
        }
    }
    public string Activity {get{
        long gap=(long)clock.Elapsed.TotalSeconds-changed;
        return "已用 "+Elapsed+(gap>=60?"  ·  "+gap/60+" 分钟未收到新进度":"");
    }}
    public void End(bool ok,int exit,bool cancelled){
        if(!ok)Summary();
        SupportLog.Write("job "+(ok?"complete":cancelled?"cancelled":"failed")+" stage="+Stage+" exit="+exit+" seconds="+(int)clock.Elapsed.TotalSeconds);
        try{if(ok && state!=null)File.Delete(state);}catch{}
        foreach(var p in new[]{Feed,Feed+".tmp"})try{File.Delete(p);}catch{}
    }
}
