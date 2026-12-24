# Render the original vector monogram and empty-library gradient at native sizes.
$ErrorActionPreference='Stop'
Add-Type -AssemblyName PresentationCore,PresentationFramework,WindowsBase
$dest=Join-Path $PSScriptRoot 'Brand'
New-Item -ItemType Directory -Path $dest -Force | Out-Null
function New-InterfaceAsset([string]$file,[int]$width,[int]$height,[bool]$icon) {
    $visual=[Windows.Media.DrawingVisual]::new()
    $ctx=$visual.RenderOpen()
    $ctx.PushTransform([Windows.Media.ScaleTransform]::new($width/1024.0,$height/1024.0))
    $bg=[Windows.Media.LinearGradientBrush]::new()
    $bg.StartPoint=[Windows.Point]::new(.05,0)
    $bg.EndPoint=[Windows.Point]::new(.98,1)
    $colors=if($icon){'#0A142F','#15375C','#067D83'}else{'#0B1129','#142A47','#135E68'}
    foreach($i in 0,1,2) {
        $bg.GradientStops.Add([Windows.Media.GradientStop]::new([Windows.Media.ColorConverter]::ConvertFromString($colors[$i]),$i/2.0))
    }
    $ctx.DrawRectangle($bg,$null,[Windows.Rect]::new(0,0,1024,1024))
    if($icon){
        # Matched diagonal cuts in the centre keep the negative space open at small sizes.
        $white=[Windows.Media.BrushConverter]::new().ConvertFromString('#F7FAFF')
        $aqua=[Windows.Media.BrushConverter]::new().ConvertFromString('#62F1D3')
        $ctx.DrawGeometry($white,$null,[Windows.Media.Geometry]::Parse('M144,723 L144,302 L238,302 L397,543 L397,302 L492,302 L492,723 L401,723 L239,480 L239,723 Z'))
        $ctx.DrawGeometry($aqua,$null,[Windows.Media.Geometry]::Parse('M879,302 L823,392 L676,392 C628,392 626,447 670,456 L774,477 C938,509 903,723 750,723 L505,723 L565,633 L748,633 C797,633 798,577 751,567 L648,546 C486,513 513,302 674,302 Z'))
    }
    $ctx.Pop()
    $ctx.Close()
    $raster=[Windows.Media.Imaging.RenderTargetBitmap]::new($width,$height,96,96,[Windows.Media.PixelFormats]::Pbgra32)
    $raster.Render($visual)
    $rgb=[Windows.Media.Imaging.FormatConvertedBitmap]::new($raster,[Windows.Media.PixelFormats]::Bgr24,$null,0)
    if($icon){$encoder=[Windows.Media.Imaging.PngBitmapEncoder]::new()}
    else{$encoder=[Windows.Media.Imaging.JpegBitmapEncoder]::new();$encoder.QualityLevel=97}
    $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($rgb))
    $s=[IO.File]::Create((Join-Path $dest $file))
    try{$encoder.Save($s)}finally{$s.Dispose()}
}
foreach($size in 1024,180,167,152,120,87,80,76,60,58,40){
    New-InterfaceAsset "NS-$size.png" $size $size $true
}
New-InterfaceAsset 'gradient.jpg' 2048 1536 $false
