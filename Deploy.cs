using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Media;
using System.Web.Script.Serialization;
using A=System.Windows.Automation.AutomationElement;
using P=System.IO.Path;

public class Deployment {
    public string device,token,build,error;
    public bool installed;
}
public partial class Manager {
    string stopDeploy;
    bool Cancelled(){return stopDeploy!=null && File.Exists(stopDeploy);}
    void DeploymentUi(){
        B("StopDeploy").Click+=(s,e)=>{
            if(stopDeploy!=null){
                File.WriteAllText(stopDeploy,"stop");
                Status("正在停止等待和传输。AltServer 已开始的安装需在其窗口取消。");
            }
        };
    }
    string PromptCode(string hint){
        var win=new Window{Title="AltServer 双重验证",Width=460,SizeToContent=SizeToContent.Height,
            WindowStartupLocation=WindowStartupLocation.CenterOwner,Owner=w,ResizeMode=ResizeMode.NoResize,
            ShowInTaskbar=false,Background=new SolidColorBrush(Color.FromRgb(0xF3,0xF5,0xF8))};
        win.Icon=AppIcon();
        var panel=new StackPanel{Margin=new Thickness(22)};
        panel.Children.Add(new TextBlock{Text=hint,TextWrapping=TextWrapping.Wrap,Margin=new Thickness(0,0,0,12),Foreground=new SolidColorBrush(Color.FromRgb(0x17,0x29,0x41))});
        var box=new TextBox{Margin=new Thickness(0,0,0,14),Padding=new Thickness(7,5,7,5),MaxLength=8,FontSize=16};
        panel.Children.Add(box);
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right};
        var ok=new Button{Content="确定",Padding=new Thickness(16,6,16,6),Margin=new Thickness(0,0,8,0),IsDefault=true,MinWidth=72};
        var cancel=new Button{Content="取消",Padding=new Thickness(16,6,16,6),IsCancel=true,MinWidth=72};
        buttons.Children.Add(ok); buttons.Children.Add(cancel); panel.Children.Add(buttons);
        win.Content=panel;
        string result=null;
        ok.Click+=(s,e)=>{ result=box.Text.Trim(); win.DialogResult=true; };
        cancel.Click+=(s,e)=>{ win.DialogResult=false; };
        win.Loaded+=(s,e)=>box.Focus();
        return win.ShowDialog()==true?result:null;
    }
    async Task<string> Deploy(string ipa,string guard,IEnumerable<string> ignore=null){
        stopDeploy=P.Combine(P.GetTempPath(),Guid.NewGuid().ToString("N")+".stop");
        var stop=B("StopDeploy");
        stop.Visibility=System.Windows.Visibility.Visible;
        var bar=C<ProgressBar>("Progress");
        try{
            Status("正在核实 USB 设备、现有应用和 IPA…");
            if(String.IsNullOrEmpty(guard))throw new Exception("未执行游戏库保护检查，禁止安装。");
            var checkArgs=new List<string>{"check",ipa,guard};
            if(ignore!=null)foreach(var name in ignore)checkArgs.Add("--ignore-unknown="+name);
            var pre=await Task.Run(()=>RunScript<Deployment>("deploy.py",checkArgs.ToArray()));
            if(pre==null || pre.error!=null || pre.token!=guard || String.IsNullOrEmpty(pre.build))
                throw new Exception(pre!=null && pre.error!=null?pre.error:"设备保护检查未通过，未调用 AltServer。");
            if(Cancelled())return "已停止。";
            if(!pre.installed){
                var idBox=C<TextBox>("AppleId"); var pwBox=C<PasswordBox>("ApplePassword");
                string appleId=idBox!=null?idBox.Text.Trim():"";
                string applePassword=pwBox!=null?pwBox.Password:"";
                var askCode=new Func<string,string>(hint=>(string)w.Dispatcher.Invoke(new Func<string>(()=>PromptCode(hint))));
                Status("目标设备 "+pre.device+"   ·   启动 AltServer 并尝试自动提交 IPA…");
                var phase=await Task.Run(()=>AltServerUi.Submit(pre.device,ipa,Cancelled,appleId,applePassword,askCode));
                if(Cancelled())return "已停止等待。";
                Status(phase);
                C<TextBlock>("Summary").Text=phase;
                C<TextBlock>("Summary").ToolTip=phase;
                output=P.GetDirectoryName(ipa);
                Actions();
            } else Status("设备已经安装此版本，跳过签名，核对新增资源…");
            var args=new[]{"sync",ipa,pre.token,stopDeploy}.Concat(paths).ToArray();
            using(var p=Process.Start(Python("deploy.py",args))){
                var errors=p.StandardError.ReadToEndAsync();
                var parser=new JavaScriptSerializer();
                string line,result=null;
                while((line=await p.StandardOutput.ReadLineAsync())!=null){
                    if(!line.StartsWith("{"))continue;
                    var msg=parser.Deserialize<UsbEvent>(line);
                    if(msg.error!=null)throw new Exception(msg.error);
                    if(msg.status!=null){
                        var note=msg.status;
                        if(msg.total>0){
                            bar.IsIndeterminate=false;
                            bar.Value=100.0*msg.done/msg.total;
                            note=String.Format("{0:0.0}%  ·  {1:0.0} MiB/s  ·  {2}",bar.Value,msg.speed,msg.status);
                        }
                        Status(note);
                        C<TextBlock>("Summary").Text=note;
                    }
                    if(msg.message!=null)result=msg.message;
                }
                var stderr=await errors;
                if(result==null)throw new Exception(stderr.Length==0?"未收到设备结果。":stderr);
                return result;
            }
        }finally{
            stop.Visibility=System.Windows.Visibility.Collapsed;
            if(File.Exists(stopDeploy))File.Delete(stopDeploy);
            stopDeploy=null;
            C<TextBlock>("Summary").ToolTip=null;
            Filter();
        }
    }
}

// Use the desktop app's visible controls. Do not read account dialogs, log
// credentials, acknowledge prompts, or pick an inexact device name.
internal static class AltServerUi {
    delegate bool EnumProc(IntPtr h,IntPtr l);
    class WinCtl { public IntPtr hwnd; public string cls,text; public bool isEdit,isButton,isStatic,isPassword; }
    class TopWin { public IntPtr hwnd; public string cls,title; public List<WinCtl> kids; public string Text(){
        var sb=new StringBuilder(title??"");
        foreach(var k in kids)if(k.isStatic && !String.IsNullOrEmpty(k.text))sb.Append("\n").Append(k.text);
        return sb.ToString();
    } }
    [DllImport("user32.dll")] static extern void keybd_event(byte vk,byte scan,uint flags,UIntPtr extra);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int vk);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc cb,IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent,EnumProc cb,IntPtr l);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder s,int max);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h,StringBuilder s,int max);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h,int index);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h,uint msg,IntPtr w,IntPtr l);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x,int y);
    [DllImport("user32.dll")] static extern void mouse_event(uint flags,uint dx,uint dy,uint data,UIntPtr extra);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr h,uint msg,IntPtr w,string l);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool OpenProcessToken(IntPtr h,uint access,out IntPtr token);
    [DllImport("advapi32.dll",SetLastError=true)] static extern bool GetTokenInformation(IntPtr token,int cls,out uint info,uint len,out uint ret);
    [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint access,bool inherit,int pid);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    static A[] Find(A root,TreeScope scope,AutomationProperty prop,object value){
        return root.FindAll(scope,new PropertyCondition(prop,value)).Cast<A>().ToArray();
    }
    static A[] Windows(int pid){
        var list=new List<A>();
        try{
            EnumWindows((h,l)=>{
                uint owner;
                GetWindowThreadProcessId(h,out owner);
                if(owner==(uint)pid && IsWindowVisible(h)){
                    try{ var e=A.FromHandle(h); if(e!=null)list.Add(e); }catch{}
                }
                return true;
            },IntPtr.Zero);
        }catch{}
        return list.ToArray();
    }
    static string WinText(IntPtr h){
        var sb=new StringBuilder(512);
        try{ GetWindowText(h,sb,sb.Capacity); }catch{}
        return sb.ToString();
    }
    static string WinClass(IntPtr h){
        var sb=new StringBuilder(256);
        try{ GetClassName(h,sb,sb.Capacity); }catch{}
        return sb.ToString();
    }
    static TopWin BuildTop(IntPtr h){
        var top=new TopWin{hwnd=h,cls=WinClass(h),title=WinText(h),kids=new List<WinCtl>()};
        EnumChildWindows(h,(c,x)=>{
            string cls=WinClass(c);
            long style=0;
            try{ style=(uint)GetWindowLong(c,-16); }catch{}
            top.kids.Add(new WinCtl{hwnd=c,cls=cls,text=WinText(c),
                isEdit=cls.IndexOf("EDIT",StringComparison.OrdinalIgnoreCase)>=0,
                isButton=cls.IndexOf("BUTTON",StringComparison.OrdinalIgnoreCase)>=0,
                isStatic=cls.IndexOf("STATIC",StringComparison.OrdinalIgnoreCase)>=0,
                isPassword=(style & 0x20)!=0});
            return true;
        },IntPtr.Zero);
        return top;
    }
    static List<TopWin> TopWindows(int pid,bool visibleOnly=true){
        var list=new List<TopWin>();
        try{
            EnumWindows((h,l)=>{
                uint owner;
                GetWindowThreadProcessId(h,out owner);
                if(owner==(uint)pid && (!visibleOnly || IsWindowVisible(h)))
                    list.Add(BuildTop(h));
                return true;
            },IntPtr.Zero);
        }catch{}
        return list;
    }
    internal static string DetectDialog(IntPtr hwnd){
        var win=BuildTop(hwnd);
        if(IsLoginWindow(win))return "login";
        if(IsCodeWindow(win))return "code";
        if(IsUpdateWindow(win))return "update";
        return "";
    }
    internal static string FillLogin(IntPtr hwnd,string appleId,string password){
        return SubmitLogin(BuildTop(hwnd),appleId,password);
    }
    internal static string FillCode(IntPtr hwnd,Func<string,string> askCode){
        return SubmitCode(BuildTop(hwnd),askCode);
    }
    static List<WinCtl> WinEdits(TopWin win){
        return win.kids.Where(c=>c.isEdit).ToList();
    }
    static WinCtl WinButton(TopWin win,params string[] names){
        foreach(var b in win.kids.Where(c=>c.isButton)){
            string n=(b.text??"").Trim();
            if(n.Length==0)continue;
            foreach(var want in names)
                if(n.Equals(want,StringComparison.OrdinalIgnoreCase)||n.StartsWith(want+" ",StringComparison.OrdinalIgnoreCase))return b;
        }
        return null;
    }
    static bool SetWinText(IntPtr h,string value){
        try{ SendMessage(h,0x000C,IntPtr.Zero,value); return true; }catch{return false;}
    }
    static bool ClickWinButton(WinCtl btn){
        if(btn==null)return false;
        try{ PostMessage(btn.hwnd,0x00F5,IntPtr.Zero,IntPtr.Zero); return true; }catch{return false;}
    }
    static bool IsLoginWindow(TopWin win){
        string text=win.Text();
        if(text.IndexOf("enter your Apple ID and password",StringComparison.OrdinalIgnoreCase)>=0)return true;
        return text.IndexOf("Apple ID",StringComparison.OrdinalIgnoreCase)>=0 &&
               text.IndexOf("Password",StringComparison.OrdinalIgnoreCase)>=0 && WinEdits(win).Count>=2;
    }
    static bool IsCodeWindow(TopWin win){
        string text=win.Text();
        return text.IndexOf("6-digit verification code",StringComparison.OrdinalIgnoreCase)>=0 ||
               text.IndexOf("Two-Factor Authentication",StringComparison.OrdinalIgnoreCase)>=0 ||
               text.IndexOf("Verification Code",StringComparison.OrdinalIgnoreCase)>=0;
    }
    static bool IsUpdateWindow(TopWin win){
        string t=win.Text();
        return t.IndexOf("软件更新",StringComparison.Ordinal)>=0 ||
               t.IndexOf("Software Update",StringComparison.OrdinalIgnoreCase)>=0 ||
               t.IndexOf("Skip This Version",StringComparison.OrdinalIgnoreCase)>=0 ||
               t.IndexOf("Remind Me Later",StringComparison.OrdinalIgnoreCase)>=0 ||
               t.IndexOf("Install Update",StringComparison.OrdinalIgnoreCase)>=0;
    }
    static string SubmitLogin(TopWin win,string appleId,string password){
        var edits=WinEdits(win);
        if(edits.Count<2)return "AltServer 登录框结构无法识别";
        var email=edits.FirstOrDefault(e=>!e.isPassword);
        var pw=edits.FirstOrDefault(e=>e.isPassword);
        if(email==null)email=edits[0];
        if(pw==null)pw=edits.FirstOrDefault(e=>e!=email);
        if(email==null || pw==null)return "AltServer 登录框结构无法识别";
        if(!SetWinText(email.hwnd,appleId) || !SetWinText(pw.hwnd,password))return "无法填写 AltServer 登录框";
        var btn=WinButton(win,"Install","OK","Sign In","Log In","登录","确定");
        if(btn==null || !ClickWinButton(btn))return "无法点击 AltServer 登录按钮";
        return null;
    }
    static string SubmitCode(TopWin win,Func<string,string> askCode){
        var edits=WinEdits(win);
        if(edits.Count<1)return "AltServer 验证码框结构无法识别";
        string code=askCode==null?null:askCode("Apple 要求双重验证。请输入发送到 Apple 设备的 6 位验证码：");
        if(String.IsNullOrWhiteSpace(code)){
            var cancel=WinButton(win,"Cancel","取消");
            if(cancel!=null)ClickWinButton(cancel);
            return "已取消双重验证输入";
        }
        code=new string(code.Where(char.IsDigit).ToArray());
        if(code.Length==0)return "验证码中没有数字";
        if(!SetWinText(edits[0].hwnd,code))return "无法填写 AltServer 验证码";
        var btn=WinButton(win,"Submit","OK","Continue","提交","确定");
        if(btn==null || !ClickWinButton(btn))return "无法点击 AltServer 验证码按钮";
        return null;
    }
    static void CloseTopWin(TopWin win){
        try{ PostMessage(win.hwnd,0x0010,IntPtr.Zero,IntPtr.Zero); }catch{}
    }
    static bool? Elevated(int pid){
        IntPtr proc=IntPtr.Zero,tok=IntPtr.Zero;
        try{
            proc=OpenProcess(0x1000,false,pid);
            if(proc==IntPtr.Zero)return null;
            if(!OpenProcessToken(proc,0x0008,out tok))return null;
            uint elev=0,ret=0;
            if(!GetTokenInformation(tok,20,out elev,4,out ret))return null;
            return elev!=0;
        }catch{return null;}
        finally{
            if(tok!=IntPtr.Zero)CloseHandle(tok);
            if(proc!=IntPtr.Zero)CloseHandle(proc);
        }
    }
    static bool Invoke(A node){
        object p;
        if(node==null || !node.Current.IsEnabled || !node.TryGetCurrentPattern(InvokePattern.Pattern,out p))return false;
        try{ ((InvokePattern)p).Invoke(); return true; }catch{return false;}
    }
    static bool IsErrorText(string text){
        foreach(var key in new[]{"Incorrect Apple ID","Incorrect verification code","Wrong password","app-specific password","Apple declined","Incorrect"})
            if(text.IndexOf(key,StringComparison.OrdinalIgnoreCase)>=0)return true;
        return false;
    }
    static string FirstUsefulLine(string text){
        foreach(var raw in text.Split(new[]{'\r','\n'},StringSplitOptions.RemoveEmptyEntries)){
            var line=raw.Trim();
            if(line.Length==0 || line=="Cancel" || line=="OK" || line=="Install" || line=="Submit")continue;
            return line.Length>160?line.Substring(0,160):line;
        }
        return "";
    }
    static A Tray(){
        var roots=new List<A>();
        foreach(string name in new[]{"Shell_TrayWnd","TopLevelWindowForOverflowXamlIsland","NotifyIconOverflowWindow"}){
            try{ roots.AddRange(Find(A.RootElement,TreeScope.Children,A.ClassNameProperty,name)); }catch{}
        }
        try{
            foreach(var p in Process.GetProcessesByName("explorer"))
                roots.AddRange(Find(A.RootElement,TreeScope.Children,A.ProcessIdProperty,p.Id));
        }catch{}
        foreach(var root in roots){
            try{
                foreach(var b in Find(root,TreeScope.Descendants,A.ControlTypeProperty,ControlType.Button)){
                    string n=b.Current.Name??"";
                    if(n.IndexOf("AltServer",StringComparison.OrdinalIgnoreCase)>=0)return b;
                }
            }catch{}
        }
        return null;
    }
    static void OpenOverflow(){
        try{
            foreach(var tray in Find(A.RootElement,TreeScope.Children,A.ClassNameProperty,"Shell_TrayWnd")){
                foreach(var b in Find(tray,TreeScope.Descendants,A.ControlTypeProperty,ControlType.Button)){
                    string n=(b.Current.Name??"")+" "+(b.Current.HelpText??"");
                    if(n.IndexOf("hidden icons",StringComparison.OrdinalIgnoreCase)>=0 ||
                       n.IndexOf("显示隐藏",StringComparison.Ordinal)>=0 || n.IndexOf("隐藏的图标",StringComparison.Ordinal)>=0){
                        Invoke(b); return;
                    }
                }
            }
        }catch{}
    }
    static bool OpenTray(A tray){
        if(tray==null || new[]{16,17,18,91,92}.Any(k=>GetAsyncKeyState(k)<0))return false;
        object pattern;
        if(tray.TryGetCurrentPattern(InvokePattern.Pattern,out pattern)){
            keybd_event(16,0,0,UIntPtr.Zero);
            try{((InvokePattern)pattern).Invoke();Thread.Sleep(160);}
            finally{keybd_event(16,0,2,UIntPtr.Zero);}
            return true;
        }
        try{
            var r=tray.Current.BoundingRectangle;
            if(r.IsEmpty || r.Width<=0 || r.Height<=0)return false;
            SetCursorPos((int)(r.Left+r.Width/2),(int)(r.Top+r.Height/2));
            Thread.Sleep(80);
            keybd_event(16,0,0,UIntPtr.Zero);
            try{
                mouse_event(0x0002,0,0,0,UIntPtr.Zero);
                mouse_event(0x0004,0,0,0,UIntPtr.Zero);
                Thread.Sleep(160);
            }finally{keybd_event(16,0,2,UIntPtr.Zero);}
            return true;
        }catch{return false;}
    }
    static bool ChooseFile(int pid,string path){
        foreach(var win in Windows(pid).Where(x=>x.Current.ClassName=="#32770")){
            var hosts=Find(win,TreeScope.Descendants,A.AutomationIdProperty,"1148");
            if(hosts.Length!=1)continue;
            var edit=Find(hosts[0],TreeScope.Descendants,A.ControlTypeProperty,ControlType.Edit);
            var open=Find(win,TreeScope.Descendants,A.AutomationIdProperty,"1").Where(x=>
                x.Current.ControlType==ControlType.Button && (x.Current.Name.StartsWith("打开") || x.Current.Name.StartsWith("Open"))).ToArray();
            if(edit.Length!=1 || open.Length!=1 || edit[0].Current.IsPassword)continue;
            var value=(ValuePattern)edit[0].GetCurrentPattern(ValuePattern.Pattern);
            if(value.Current.IsReadOnly || value.Current.Value.Length!=0)continue;
            value.SetValue(path);
            return value.Current.Value==path && Invoke(open[0]);
        }
        return false;
    }
    public static string Submit(string device,string ipa,Func<bool> stopped,string appleId=null,string password=null,Func<string,string> askCode=null){
        const string fallback="等待安装 · 按住 Shift 点 AltServer 托盘图标 → Sideload .ipa → 选择设备和输出目录中的 IPA";
        if(String.IsNullOrWhiteSpace(device))return fallback;
        var apps=Process.GetProcessesByName("AltServer");
        if(apps.Length==0){
            var shortcut=P.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs),"AltServer.lnk");
            if(!File.Exists(shortcut))shortcut=P.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms),"AltServer.lnk");
            if(!File.Exists(shortcut))return fallback;
            Process.Start(new ProcessStartInfo(shortcut){UseShellExecute=true});
            for(int i=0;i<28 && !stopped();i++){
                Thread.Sleep(500);
                apps=Process.GetProcessesByName("AltServer");
                if(apps.Length>0)break;
            }
        }
        if(apps.Length!=1 || stopped())return fallback;
        int pid=apps[0].Id;
        try{
            bool? alt=Elevated(pid),self=Elevated(Process.GetCurrentProcess().Id);
            if(alt==true && self!=true)
                return "AltServer 正在以管理员身份运行，管理器需要以相同权限才能自动操作。请以管理员身份重新打开管理器，或手动完成安装。";
            for(int i=0;i<12 && !stopped();i++){
                bool closed=false;
                foreach(var win in TopWindows(pid)){
                    if(IsUpdateWindow(win)){
                        var skip=WinButton(win,"Skip This Version","Skip","Remind Me Later","Later","稍后","跳过");
                        if(skip!=null && ClickWinButton(skip))closed=true;
                        else { CloseTopWin(win); closed=true; }
                    }
                }
                if(!closed)break;
                Thread.Sleep(400);
            }
            A icon=null;
            for(int i=0;i<16 && !stopped() && icon==null;i++){
                icon=Tray();
                if(icon==null){ OpenOverflow(); Thread.Sleep(350); icon=Tray(); }
                if(icon==null)Thread.Sleep(350);
            }
            if(stopped())return "已停止。";
            if(icon==null || !OpenTray(icon))
                return "未找到 AltServer 托盘图标。请确认 AltServer 已启动且托盘图标可见，或按住 Shift 点击托盘图标手动安装。";
            bool expanded=false,picked=false,submitted=false,auto=!String.IsNullOrWhiteSpace(appleId) && !String.IsNullOrEmpty(password);
            int loginTries=0,codeTries=0;
            IntPtr lastLogin=IntPtr.Zero,lastCode=IntPtr.Zero;
            long submittedAt=0,lastLoginAt=0,lastCodeAt=0;
            for(int i=0;i<240 && !stopped();i++){
                if(apps[0].HasExited)return submitted?"AltServer 已退出，请查看 AltServer 窗口。":fallback;
                var tops=TopWindows(pid);
                bool handled=false;
                foreach(var win in tops){
                    if(IsLoginWindow(win)){
                        string text=win.Text();
                        if(lastLogin==win.hwnd && lastLogin!=IntPtr.Zero && Environment.TickCount-lastLoginAt<12000){
                            if(IsErrorText(text))return "AltServer 登录未通过，请检查 Apple ID 和密码，并在 AltServer 窗口手动完成。正在等待设备更新…";
                            continue;
                        }
                        if(!auto)return "已提交 IPA，请在 AltServer 窗口填写 Apple ID 和密码。正在等待设备更新…";
                        if(loginTries>=1)return "AltServer 登录未通过，请检查 Apple ID 和密码。正在等待设备更新…";
                        string err=SubmitLogin(win,appleId,password);
                        loginTries++;
                        if(err!=null)return err+"。请在 AltServer 窗口手动登录。正在等待设备更新…";
                        lastLogin=win.hwnd; lastLoginAt=Environment.TickCount;
                        submitted=true; submittedAt=Environment.TickCount; handled=true; Thread.Sleep(700); break;
                    }
                    if(IsCodeWindow(win)){
                        string text=win.Text();
                        if(lastCode==win.hwnd && lastCode!=IntPtr.Zero && Environment.TickCount-lastCodeAt<15000){
                            if(IsErrorText(text) && codeTries<2){ lastCode=IntPtr.Zero; }
                            else continue;
                        }
                        if(!auto || askCode==null)return "已提交 IPA，请在 AltServer 窗口输入双重验证码。正在等待设备更新…";
                        if(codeTries>=2)return "AltServer 双重验证未通过，请在 AltServer 窗口手动完成。正在等待设备更新…";
                        string err=SubmitCode(win,askCode);
                        codeTries++;
                        if(err!=null)return err+"。请在 AltServer 窗口手动完成验证。正在等待设备更新…";
                        lastCode=win.hwnd; lastCodeAt=Environment.TickCount;
                        submitted=true; submittedAt=Environment.TickCount; handled=true; Thread.Sleep(700); break;
                    }
                    if(IsUpdateWindow(win)){ CloseTopWin(win); handled=true; Thread.Sleep(300); break; }
                    if(submitted && win.cls=="#32770"){
                        string text=win.Text();
                        if(IsErrorText(text))return "AltServer 提示："+FirstUsefulLine(text)+"。请在 AltServer 窗口手动处理。正在等待设备更新…";
                    }
                }
                if(handled)continue;
                if(submitted){
                    bool authOpen=tops.Any(w=>IsLoginWindow(w)||IsCodeWindow(w));
                    long wait=loginTries+codeTries>0?9000:15000;
                    if(!authOpen && Environment.TickCount-submittedAt>wait)
                        return "已提交 IPA"+(auto?"并自动填写 AltServer 登录信息":"")+"。正在等待设备更新…";
                    if(Environment.TickCount-submittedAt>150000)
                        return "已提交 IPA，但 AltServer 仍在等待登录或验证。请在 AltServer 窗口完成。正在等待设备更新…";
                    Thread.Sleep(350);
                    continue;
                }
                var wins=Windows(pid);
                if(!expanded){
                    var items=wins.Where(a=>a.Current.ControlType==ControlType.Menu || a.Current.ClassName=="#32768")
                        .SelectMany(x=>Find(x,TreeScope.Descendants,A.ControlTypeProperty,ControlType.MenuItem)).ToArray();
                    var entry=items.SingleOrDefault(x=>x.Current.Name.StartsWith("Sideload .ipa",StringComparison.OrdinalIgnoreCase));
                    if(entry==null){ Thread.Sleep(250); continue; }
                    object pattern;
                    if(!entry.TryGetCurrentPattern(ExpandCollapsePattern.Pattern,out pattern))return fallback;
                    try{ ((ExpandCollapsePattern)pattern).Expand(); }catch{return fallback;}
                    expanded=true;
                }else if(!picked){
                    var items=wins.Where(a=>a.Current.ControlType==ControlType.Menu || a.Current.ClassName=="#32768")
                        .SelectMany(x=>Find(x,TreeScope.Descendants,A.ControlTypeProperty,ControlType.MenuItem)).ToArray();
                    var matches=items.Where(x=>x.Current.Name==device).ToArray();
                    if(matches.Length>1)return fallback;
                    if(matches.Length==1 && Invoke(matches[0]))picked=true;
                }else if(!submitted){
                    if(ChooseFile(pid,ipa)){ submitted=true; submittedAt=Environment.TickCount; }
                }
                Thread.Sleep(250);
            }
        }catch(Exception){return fallback;}
        return fallback;
    }
}
