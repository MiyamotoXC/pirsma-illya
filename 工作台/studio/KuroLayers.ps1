using namespace System.Windows
using namespace System.Windows.Media
using namespace System.Windows.Media.Imaging
$ErrorActionPreference='Stop'
Add-Type -AssemblyName PresentationCore,WindowsBase
$base=(Resolve-Path "$PSScriptRoot/../../产品/魔伊").Path
$src="$base/制作草稿/kuro-hair-sources"
function Add-CrownLayer($x,$y,$scale,$angle) {
    $dc.PushTransform([TranslateTransform]::new($x,$y))
    $dc.PushTransform([RotateTransform]::new($angle))
    $dc.PushTransform([ScaleTransform]::new($scale,$scale))
    $pink=[LinearGradientBrush]::new([ColorConverter]::ConvertFromString('#fff1f3'),[ColorConverter]::ConvertFromString('#d18d9c'),90)
    $ink=[Pen]::new([BrushConverter]::new().ConvertFromString('#78464e'),2)
    $ink.LineJoin='Round'
    $dc.DrawGeometry($pink,$ink,[Geometry]::Parse('M-38,25 Q-38,4 -63,-31 Q-43,-24 -30,-10 Q-45,-38 -41,-56 Q-28,-36 -12,-29 Q-10,-55 4,-69 Q3,-39 14,-25 Q31,-35 37,-56 Q43,-34 33,-15 Q51,-20 59,-34 Q56,-4 34,15 L28,30 Z'))
    $dc.DrawGeometry([BrushConverter]::new().ConvertFromString('#ba7787'),$null,[Geometry]::Parse('M-29,-12 Q-10,1 -11,19 L-21,20 Z M-12,-29 Q-4,-22 -1,5 Z M14,-25 Q16,-13 6,7 Z M33,-15 Q31,-2 17,10 Z'))
    $dc.Pop();$dc.Pop();$dc.Pop()
}
function Export-Pose($name,$x,$y,$scale,$angle,$step=-1) {
    $img=[BitmapImage]::new([uri]"$src/$name.png")
    $v=[DrawingVisual]::new()
    $dc=$v.RenderOpen()
    $w=$img.PixelWidth;$h=$img.PixelHeight
    $out="$base/场景/休息/$name.png"
    if($name -eq 'kuro'){$out="$base/素材库/图片/小黑-Q版-柔顺长发.png"}
    if($step -ge 0){
        $out="$base/场景/走路/$name-$step.png"
        $w=768;$h=768
        $old="$src/$name-$step.png"
        if(!(Test-Path $old)){Copy-Item -LiteralPath $out -Destination $old}
        $dx=if($name -eq 'kuro-side'){-10*$step}else{-6*$step}
        $dy=if($name -eq 'kuro-angle'){2*$step}else{0}
        $dc.PushClip([RectangleGeometry]::new([Rect]::new(0,295,768,473)))
        $dc.DrawImage([BitmapImage]::new([uri]$old),[Rect]::new(0,0,768,768))
        $dc.Pop()
        $dc.PushTransform([TranslateTransform]::new($dx,$dy))
        $dc.PushTransform([ScaleTransform]::new(768/1254,768/1254))
        $dc.PushClip([Geometry]::Parse('M0,0 H1254 V556 H801 L757,507 H630 L563,564 H0 Z'))
    }elseif($name -ne 'kuro' -and !(Test-Path "$src/$name-old.png")){Copy-Item -LiteralPath $out -Destination "$src/$name-old.png"}
    Add-CrownLayer $x $y $scale $angle
    $dc.DrawImage($img,[Rect]::new(0,0,$img.PixelWidth,$img.PixelHeight))
    $dc.Close()
    $frame=[RenderTargetBitmap]::new($w,$h,96,96,[PixelFormats]::Pbgra32)
    $frame.Render($v)
    $encoder=[PngBitmapEncoder]::new()
    $encoder.Frames.Add([BitmapFrame]::Create($frame))
    $stream=[IO.File]::Create($out)
    try{$encoder.Save($stream)}finally{$stream.Dispose()}
}
Export-Pose kuro 535 69 .9 0
Export-Pose kuro-sit 622 301 1 0
Export-Pose kuro-duckSit 616 397 .98 0
Export-Pose kuro-sideLay 252 601 1.05 -24
foreach($step in 0,1){
    Export-Pose kuro-side 652 139 1.05 -10 $step
    Export-Pose kuro-angle 650 116 1.05 -6 $step
}
