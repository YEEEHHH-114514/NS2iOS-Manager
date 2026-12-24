$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
Add-Type -AssemblyName PresentationFramework
$asm=[Reflection.Assembly]::LoadFrom((Resolve-Path 'build/App/Manager.exe').Path)
$base=Join-Path $pwd ('build\QA\diag-'+[Guid]::NewGuid().ToString('N'))
$root=New-Item -ItemType Directory -Path $base
$inputDir=(New-Item -ItemType Directory -Path "$base\TEST-PRIVATE").FullName
$flags=[Reflection.BindingFlags]'NonPublic,Static'
$events=Join-Path $base 'events.txt'
[SupportLog].GetField('folder',$flags).SetValue($null,$base)
[SupportLog].GetField('file',$flags).SetValue($null,$events)
[JobMonitor].GetField('dir',$flags).SetValue($null,$base)
[SupportLog].GetMethod('Start',$flags).Invoke($null,@())
$job=[JobMonitor]::new($inputDir)
$job.At(3,'test')
[IO.File]::WriteAllText($job.Feed,'{"step":"compiling","done":50,"total":100,"cached":4}')
$job.Poll()
if($job.Fraction -ne 0.5 -or !$job.Detail.Contains('50/100')){throw 'progress'}
[IO.File]::WriteAllText($job.Feed,'{')
$job.Poll()
if($job.Fraction -ne 0.5){throw 'partial JSON'}
[IO.File]::WriteAllText($job.Feed,'{"step":"c1 guard"}')
$job.Poll()
if($job.Fraction -ne -1){throw 'unknown fraction'}
$job.End($false,1,$false)
if([JobMonitor]::Previous($inputDir) -ne 3 -or (Test-Path $job.Feed)){throw 'retry marker'}
$job=[JobMonitor]::new($inputDir)
$job.End($true,0,$false)
if([JobMonitor]::Previous($inputDir) -ne 0){throw 'marker cleanup'}
$work="$inputDir\0100000000000001_pack"
New-Item -ItemType Directory -Path "$work\shader","$work\logs" | Out-Null
'[stage] 3 shaders' | Set-Content "$work\logs\steps.log" -Encoding ascii
if([JobMonitor]::Previous($inputDir) -ne 3){throw 'legacy marker'}
'ImportError python314.dll C:\TEST-PRIVATE\secret.txt email@example.com 0123456789abcdef' | Set-Content "$work\logs\shaders.log" -Encoding ascii
$job.Observe("[20:30:02] work folder: $work")
$job.Summary()
$lines=Get-Content $events -Raw -Encoding utf8
if($lines -notmatch 'python314.dll' -or $lines -match 'TEST-PRIVATE|secret.txt|email@example.com|0123456789abcdef'){throw 'privacy'}
$view=[Windows.Markup.XamlReader]::Load($asm.GetManifestResourceStream("Convert.xaml"))
if(!$view.FindName('Diagnostics') -or !$view.FindName('SubProgress')){throw 'XAML'}
'PASS progress, partial JSON, cleanup, retry marker, legacy, privacy, XAML'
