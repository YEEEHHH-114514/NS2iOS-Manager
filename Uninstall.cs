using System;
using System.IO;
using System.Linq;
using System.Diagnostics;
using System.Windows.Forms;
class Uninstall {
    [STAThread] public static void Main() {
        try {
            string dir=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"Runtime","Uninstall");
            var files=Directory.GetFiles(dir,"unins???.exe").Where(f=>File.Exists(Path.ChangeExtension(f,"dat"))).ToArray();
            if(files.Length!=1) throw new Exception("请从 Windows 设置的「已安装的应用」卸载 NS2iOS Manager。");
            Process.Start(new ProcessStartInfo(files[0]){UseShellExecute=true,WorkingDirectory=dir});
        } catch(Exception e){MessageBox.Show(e.Message,"NS2iOS Manager");}
    }
}
