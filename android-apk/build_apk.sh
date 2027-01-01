#!/bin/bash
# 手动构建 JMComicTool-Remote.apk（无需 Android Studio/Gradle）
# 依赖: JDK 8+ (d8 用 R8 稳定版 jar), Android build-tools r34, platform android.jar
# 用法: ./build_apk.sh <build-tools目录> <android.jar> <输出.apk>
set -e
BT="${1:?usage: build_apk.sh <build-tools-dir> <android.jar> <out.apk>}"
AJ="${2:?}"
OUT="${3:?}"
JDK_BIN="$(dirname "$(readlink -f "$(which javac)")")"
WORK="$(mktemp -d)"
SRC="$(cd "$(dirname "$0")" && pwd)"
# 从 Google Maven 拿稳定版 R8（build-tools 34 自带 d8 有已知 NPE bug）
R8="$WORK/r8.jar"
[ -f "$R8" ] || curl -sL -o "$R8" https://dl.google.com/android/maven2/com/android/tools/r8/8.5.35/r8-8.5.35.jar
# 图标
python3 - "$SRC" <<'PY'
import sys
from PIL import Image
ico = Image.open(sys.argv[1] + '/../../assets/app.ico')
for dpi, s in {'mdpi': 48, 'hdpi': 72, 'xhdpi': 96, 'xxhdpi': 144}.items():
    import os
    d = os.path.join(sys.argv[1], 'src/main/res/mipmap-' + dpi)
    os.makedirs(d, exist_ok=True)
    ico.resize((s, s), Image.LANCZOS).save(d + '/ic_launcher.png')
PY
"$BT/aapt2" compile --dir "$SRC/src/main/res" -o "$WORK/res.zip"
"$BT/aapt2" link -o "$WORK/base.apk" -I "$AJ" --manifest "$SRC/src/main/AndroidManifest.xml" "$WORK/res.zip"
"$JDK_BIN/javac" --release 8 -nowarn -classpath "$AJ" -d "$WORK/classes" "$SRC/src/main/java/com/jmcomic/remote/MainActivity.java"
java -cp "$R8" com.android.tools.r8.D8 --release --lib "$AJ" --min-api 24 --output "$WORK" $(find "$WORK/classes" -name '*.class')
python3 - "$WORK" <<'PY'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1] + '/base.apk', 'a') as z:
    z.write(sys.argv[1] + '/classes.dex', 'classes.dex')
PY
"$BT/zipalign" -f -p 4 "$WORK/base.apk" "$WORK/aligned.apk"
KS="$SRC/remote.keystore"
[ -f "$KS" ] || "$JDK_BIN/keytool" -genkeypair -keystore "$KS" -storepass jmremote -keypass jmremote -alias jmremote -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=JMComic Remote,O=Personal,C=CN" 2>/dev/null
"$BT/apksigner" sign --ks "$KS" --ks-pass pass:jmremote --ks-key-alias jmremote --out "$OUT" "$WORK/aligned.apk"
echo "APK built: $OUT"
