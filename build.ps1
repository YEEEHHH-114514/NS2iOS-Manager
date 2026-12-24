$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path Brand/NS-1024.png) -or !(Test-Path Brand/gradient.jpg)) { & ./Brand.ps1 }
if (!(Test-Path Brand/NS.ico)) { & ./BuildIcon.ps1 }
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
if ((Get-FileHash build/python.zip).Hash -ne 'BA6BD811C4EEDB19195CF275770EF127E893D63701E24152606E2CB76F6D876A') { throw 'Unexpected runtime archive' }
if (!(Test-Path build/App/Runtime)) {
    Expand-Archive build/python.zip build/App/Runtime
    Copy-Item ../ns2ios-packer-data/python-deps build/App/Runtime/deps -Recurse
}
# The embedded runtime must import packages from deps for child scripts too, so no python314._pth:
# sitecustomize adds deps to sys.path on every start.
if (Test-Path build/App/Runtime/python314._pth) { Remove-Item build/App/Runtime/python314._pth }
Set-Content build/App/Runtime/sitecustomize.py @(
    'import os, sys'
    '_deps = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deps")'
    'if os.path.isdir(_deps) and _deps not in sys.path:'
    '    sys.path.insert(0, _deps)'
) -Encoding ascii
# lupa is only needed for GL/LÖVE games (the GL shader prebuilt step); the packer engine ships without it.
if (!(Test-Path build/App/Runtime/deps/lupa)) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $wheel = (Resolve-Path vendor/lupa-2.9-cp314-cp314-win_amd64.whl).Path
    [IO.Compression.ZipFile]::ExtractToDirectory($wheel, (Join-Path (Get-Location) 'build/App/Runtime/deps'))
}
Copy-Item library.py,pack.py,convert.py,usb_transfer.py,deploy.py,keycheck.py,vault.py build/App/Runtime -Force
Copy-Item Brand build/App/Runtime -Force -Recurse
# Bundle the conversion engine so a fresh install converts without a separate ns2ios-packer-data.
$engineSrc = (Resolve-Path ../ns2ios-packer-data/versions).Path
$engineDst = Join-Path (Get-Location) 'build/App/Runtime/ns2ios-packer-data'
if (Test-Path $engineDst) { Remove-Item $engineDst -Recurse -Force }
New-Item -ItemType Directory -Path "$engineDst/versions" -Force | Out-Null
Copy-Item (Join-Path $engineSrc '*') "$engineDst/versions" -Recurse -Force
Get-ChildItem $engineDst -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
Get-ChildItem $engineDst -Recurse -File -Include '*.pyc','*.pyo' | Remove-Item -Force
$bad = Get-ChildItem $engineDst -Recurse -File | Where-Object { $_.Name -match '^(prod|title)\.keys$' -or $_.Extension -in '.keys','.xci','.nsp','.nsz','.nca' }
if ($bad) { throw ('Refusing unexpected personal files in bundled engine: ' + (($bad | ForEach-Object { $_.Name }) -join ', ')) }
& build/App/Runtime/python.exe -B stage_usb.py
if ($LASTEXITCODE) { throw 'USB dependencies failed' }
& "$fw\csc.exe" /nologo /codepage:65001 /platform:x64 /target:winexe /optimize+ /out:build/App/Uninstall.exe /win32icon:Brand\NS.ico /r:System.Windows.Forms.dll Uninstall.cs
if ($LASTEXITCODE) { throw 'Uninstaller compile failed' }
& "$fw\csc.exe" /nologo /codepage:65001 /platform:x64 /target:winexe /optimize+ /out:build/App/Manager.exe /win32icon:Brand\NS.ico /resource:Brand\NS.ico,NS.ico /resource:Main.xaml,Main.xaml /resource:Usb.xaml,Usb.xaml /resource:Convert.xaml,Convert.xaml /resource:KeyCheck.xaml,KeyCheck.xaml /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Xaml.dll /r:"$fw\WPF\WindowsBase.dll" /r:"$fw\WPF\PresentationCore.dll" /r:"$fw\WPF\PresentationFramework.dll" /r:"$fw\WPF\UIAutomationClient.dll" /r:"$fw\WPF\UIAutomationTypes.dll" Manager.cs Usb.cs Deploy.cs Diagnostics.cs
if ($LASTEXITCODE) { throw 'C# compile failed' }
& build/App/Runtime/python.exe -B build/App/Runtime/library.py
if ($LASTEXITCODE) { throw 'Runtime failed' }
& build/Inno/ISCC.exe /Qp Setup.iss
if ($LASTEXITCODE) { throw 'Setup compile failed' }
