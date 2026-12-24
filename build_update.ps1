$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (!(Test-Path Brand/NS-1024.png) -or !(Test-Path Brand/gradient.jpg)) { & ./Brand.ps1 }
if (!(Test-Path Brand/NS.ico)) { & ./BuildIcon.ps1 }
$fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
& "$fw\csc.exe" /nologo /codepage:65001 /platform:x64 /target:winexe /optimize+ /out:build/App/Manager.exe /win32icon:Brand\NS.ico /resource:Brand\NS.ico,NS.ico /resource:Main.xaml,Main.xaml /resource:Usb.xaml,Usb.xaml /resource:Convert.xaml,Convert.xaml /resource:KeyCheck.xaml,KeyCheck.xaml /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Xaml.dll /r:"$fw\WPF\WindowsBase.dll" /r:"$fw\WPF\PresentationCore.dll" /r:"$fw\WPF\PresentationFramework.dll" /r:"$fw\WPF\UIAutomationClient.dll" /r:"$fw\WPF\UIAutomationTypes.dll" Manager.cs Usb.cs Deploy.cs Diagnostics.cs
if ($LASTEXITCODE) {throw 'Manager compilation failed'}
Copy-Item pack.py,deploy.py,library.py,vault.py build/App/Runtime -Force
& build/Inno/ISCC.exe /Q Upgrade.iss
if ($LASTEXITCODE) {throw 'Update compilation failed'}
