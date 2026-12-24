# Encode the iOS master as a Windows ICO (32-bit DIB and 256px PNG).
$ErrorActionPreference='Stop'
Add-Type -AssemblyName PresentationCore,PresentationFramework,WindowsBase
$brand=Join-Path $PSScriptRoot 'Brand'
$src=[Windows.Media.Imaging.BitmapFrame]::Create([Uri](Join-Path $brand 'NS-1024.png'))
$sizes=16,20,24,32,40,48,64,96,128,256
$frames=@()
foreach($n in $sizes) {
    $scale=[Windows.Media.ScaleTransform]::new($n/1024.0,$n/1024.0)
    $img=[Windows.Media.Imaging.TransformedBitmap]::new($src,$scale)
    $stream=[IO.MemoryStream]::new()
    $w=[IO.BinaryWriter]::new($stream)
    if($n -eq 256) {
        $enc=[Windows.Media.Imaging.PngBitmapEncoder]::new()
        $enc.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($img))
        $enc.Save($stream)
    } else {
        $rgba=[Windows.Media.Imaging.FormatConvertedBitmap]::new($img,[Windows.Media.PixelFormats]::Bgra32,$null,0)
        $stride=$n*4
        $pixels=[byte[]]::new($stride*$n)
        $rgba.CopyPixels($pixels,$stride,0)
        $w.Write([int]40); $w.Write([int]$n); $w.Write([int]($n*2))
        $w.Write([uint16]1); $w.Write([uint16]32); $w.Write([int]0)
        $w.Write([int]$pixels.Length); $w.Write([byte[]]::new(16))
        for($y=$n-1;$y -ge 0;$y--){$w.Write($pixels,($stride*$y),$stride)}
        $w.Write([byte[]]::new([int]([Math]::Ceiling($n/32.0)*4*$n)))
    }
    $frames+=,($stream.ToArray())
    $w.Dispose()
}
$writer=[IO.BinaryWriter]::new([IO.File]::Create((Join-Path $brand 'NS.ico')))
try {
    $writer.Write([uint16]0);$writer.Write([uint16]1);$writer.Write([uint16]$sizes.Count)
    $offset=6+16*$sizes.Count
    for($i=0;$i -lt $sizes.Count;$i++) {
        $dim=[byte]($sizes[$i]%256)
        $writer.Write($dim);$writer.Write($dim);$writer.Write([uint16]0)
        $writer.Write([uint16]1);$writer.Write([uint16]32)
        $writer.Write([int]$frames[$i].Length);$writer.Write([int]$offset)
        $offset+=$frames[$i].Length
    }
    foreach($f in $frames){$writer.Write([byte[]]$f)}
} finally {$writer.Dispose()}
