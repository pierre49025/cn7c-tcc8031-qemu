# Deploy-CarUp.ps1 — 车机侧一键部署 + 自检（PC 上运行，走 adb）
#
#   .\Deploy-CarUp.ps1                 # 装包 + 授权 + 起自检页 + dump 网络/日志
#   .\Deploy-CarUp.ps1 -StartCarPlay   # 装完直接起 CarPlay 首屏
#   .\Deploy-CarUp.ps1 -SystemPage     # 起系统设置页（看显示尺寸选项）
#   .\Deploy-CarUp.ps1 -Uninstall      # 卸载
#
param(
    [string]$Apk = 'C:\Users\Aipi\Desktop\new\CarUp7-USB无线互联伊兰特优化版.apk',
    [string]$Serial = '',
    [switch]$StartCarPlay,
    [switch]$SystemPage,
    [switch]$Uninstall,
    [int]$LogLines = 80
)

$ErrorActionPreference = 'Continue'
$Pkg = 'com.carup.car'

function Find-Adb {
    $c = Get-Command adb -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    foreach ($p in @('C:\platform-tools\adb.exe', 'C:\Users\Aipi\Desktop\new\root\adb.exe')) {
        if (Test-Path -LiteralPath $p) { return $p }
    }
    throw '找不到 adb.exe（请把 platform-tools 放到 PATH 或放在 C:\platform-tools\）'
}

$adb = Find-Adb
$dev = @()
if ($Serial) { $dev = @('-s', $Serial) }

function Sh([string]$cmd, [switch]$Quiet) {
    $out = & $adb @dev shell $cmd 2>&1
    if (-not $Quiet) { $out | ForEach-Object { "      $_" } }
    return $out
}

Write-Host ''
Write-Host '==== 0. 设备检查 ====' -ForegroundColor Cyan
$devices = (& $adb devices) -split "`r?`n" | Where-Object { $_ -match '\tdevice$' }
if (-not $devices) {
    Write-Host '没有 online 设备。先插上调试线，车机弹窗点“允许”。' -ForegroundColor Red
    & $adb devices
    exit 1
}
$model = (Sh 'getprop ro.product.model' -Quiet) -join ''
$sdk = (Sh 'getprop ro.build.version.sdk' -Quiet) -join ''
$build = (Sh 'getprop ro.build.version.incremental' -Quiet) -join ''
$abi = (Sh 'getprop ro.product.cpu.abi' -Quiet) -join ''
Write-Host "  设备: $($devices -join ', ')"
Write-Host "  型号: $model   SDK: $sdk   ABI: $abi"
Write-Host "  固件: $build"

if ($Uninstall) {
    Write-Host ''
    Write-Host '==== 卸载 ====' -ForegroundColor Cyan
    Sh "pm uninstall $Pkg"
    exit 0
}

Write-Host ''
Write-Host '==== 1. 推送并安装 ====' -ForegroundColor Cyan
if (-not (Test-Path -LiteralPath $Apk)) { Write-Host "  缺 APK: $Apk" -ForegroundColor Red; exit 1 }
$size = (Get-Item -LiteralPath $Apk).Length
Write-Host "  APK: $Apk  ($size B)"
& $adb @dev push $Apk /data/local/tmp/CarUp.apk | Select-Object -Last 1
$inst = Sh 'pm install -r -d /data/local/tmp/CarUp.apk'
if (($inst -join '') -notmatch 'Success') {
    Write-Host '  安装失败：先试 pm uninstall，再重跑本脚本（签名冲突的常见解法）' -ForegroundColor Yellow
}

Write-Host ''
Write-Host '==== 2. 运行时权限 ====' -ForegroundColor Cyan
foreach ($p in @('RECORD_AUDIO', 'READ_EXTERNAL_STORAGE', 'WRITE_EXTERNAL_STORAGE',
                 'ACCESS_FINE_LOCATION', 'ACCESS_COARSE_LOCATION')) {
    $r = (Sh "pm grant $Pkg android.permission.$p" -Quiet) -join ''
    if ($r -match 'Error') { Write-Host "      - $p（已授予或不存在）" } else { Write-Host "      + $p" }
}

Write-Host ''
Write-Host '==== 3. 特殊权限（appops）====' -ForegroundColor Cyan
foreach ($op in @('PACKAGE_USAGE_STATS', 'WRITE_SETTINGS', 'REQUEST_INSTALL_PACKAGES', 'ACTIVATE_VPN')) {
    $r = (Sh "appops set $Pkg $op allow" -Quiet) -join ''
    if ($r -match 'Error|Unknown') { Write-Host "      - $op（本机无此 op，忽略）" } else { Write-Host "      + $op" }
}

Write-Host ''
Write-Host '==== 4. UsbAutoOk 无障碍服务（自动点“允许访问 USB 设备”）====' -ForegroundColor Cyan
Sh "settings put secure enabled_accessibility_services $Pkg/com.shilapi.xcertplay.UsbAutoOk"
Sh 'settings put secure accessibility_enabled 1'
Write-Host '      ' (Sh 'settings get secure enabled_accessibility_services' -Quiet)

Write-Host ''
Write-Host '==== 5. 系统参数（防误报、防休眠、防后台杀）====' -ForegroundColor Cyan
Sh 'settings put global captive_portal_mode 0'
Sh 'settings put global captive_portal_detection_enabled 0'
Sh 'settings put system screen_off_timeout 2147483647'
Sh "cmd deviceidle whitelist +$Pkg"
Write-Host '      ok'

Write-Host ''
Write-Host '==== 6. 网络/接口现状（插上网卡后重点看 eth0）====' -ForegroundColor Cyan
Write-Host '  -- /sys/class/net --';      Sh 'ls /sys/class/net'
Write-Host '  -- ip -4 addr --';          Sh 'ip -4 addr'
Write-Host '  -- ip route --';            Sh 'ip route'
Write-Host '  -- usb 设备 --';            Sh 'lsusb'

Write-Host ''
Write-Host '==== 7. 起界面 ====' -ForegroundColor Cyan
if ($SystemPage) {
    Sh "am start -n $Pkg/com.shilapi.xcertplay.SystemPageActivity"
} elseif ($StartCarPlay) {
    Sh "am start -n $Pkg/com.shilapi.xcertplay.CarPlayHostActivity"
} else {
    Write-Host '  先起自检页（HeadUnitCheckActivity），点完让它自检再进 CarPlay'
    Sh "am start -n $Pkg/com.shilapi.xcertplay.HeadUnitCheckActivity"
}

Write-Host ''
Write-Host '==== 8. 关键日志 ====' -ForegroundColor Cyan
& $adb @dev logcat -d -t $LogLines -s xcertplay CarUp AirPlay DiPlay UsbAutoOk | Select-Object -Last $LogLines

Write-Host ''
Write-Host '完成。下一步：确认 eth0 有 IP → 再跑 .\Deploy-CarUp.ps1 -StartCarPlay，然后在 iPhone 上找这台车。' -ForegroundColor Green
