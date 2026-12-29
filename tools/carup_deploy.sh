#!/system/bin/sh
# carup_deploy.sh — 在车机上执行（需要 root）：装 CarUp、给权限、设参数、起首屏
# 用法： adb push CarUp7-USB无线互联伊兰特优化版.apk /data/local/tmp/CarUp7.apk
#        adb push carup_deploy.sh /data/local/tmp/
#        adb shell su -c 'sh /data/local/tmp/carup_deploy.sh'
set -u
PKG=com.carup.car
APK=/data/local/tmp/CarUp7.apk

echo "== 1. 装包"
[ -f "$APK" ] || { echo "!! 缺 $APK"; exit 1; }
pm install -r -d "$APK" || { echo "!! 安装失败（空间不足/签名冲突？先 pm uninstall $PKG）"; exit 1; }

echo "== 2. 运行时权限"
for p in RECORD_AUDIO READ_EXTERNAL_STORAGE WRITE_EXTERNAL_STORAGE ACCESS_FINE_LOCATION ACCESS_COARSE_LOCATION; do
  pm grant $PKG android.permission.$p 2>/dev/null && echo "   + $p"
done

echo "== 3. 特殊权限（appops）"
appops set $PKG PACKAGE_USAGE_STATS allow 2>/dev/null && echo "   + PACKAGE_USAGE_STATS"
appops set $PKG WRITE_SETTINGS allow 2>/dev/null && echo "   + WRITE_SETTINGS"
appops set $PKG REQUEST_INSTALL_PACKAGES allow 2>/dev/null

echo "== 4. 系统参数（避免误报无网络 / 允许后台）"
settings put global captive_portal_mode 0 2>/dev/null
settings put global captive_portal_detection_enabled 0 2>/dev/null
cmd deviceidle whitelist +$PKG >/dev/null 2>&1
echo "   ok"

echo "== 5. 起 CarPlay 首屏"
am start -n $PKG/com.shilapi.xcertplay.CarPlayHostActivity 2>&1 | head -3

echo "== 6. 自检"
echo "   installed: $(pm list packages | grep -c $PKG)"
echo "   version  : $(dumpsys package $PKG | grep -m1 versionName)"
echo "   running  : $(ps -A 2>/dev/null | grep -c $PKG)"
echo
echo "提示：WRITE_SECURE_SETTINGS 是 privileged 权限，普通安装拿不到；"
echo "      若沉浸模式/亮度相关功能报权限错，再按方案文档把它升成 priv-app。"
exit 0
