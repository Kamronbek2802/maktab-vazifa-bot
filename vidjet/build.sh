#!/usr/bin/env bash
# APK yig'ish (Gradle'siz): aapt2 → javac → d8 → zipalign → apksigner.
# Kerak: C:\Users\user\Android\{jdk,sdk}; imzo kaliti C:\Users\user\Android\vidjet.keystore (parol yonidagi vidjet.pass da) — repo'ga KIRMAYDI.
# Ishlatish: bash vidjet/build.sh [versiya_kodi] [versiya_nomi]
set -euo pipefail
cd "$(dirname "$0")"
A=/c/Users/user/Android; BT=$A/sdk/build-tools/34.0.0; JAR=$A/sdk/platforms/android-34/android.jar
export JAVA_HOME="$(cygpath -w $A/jdk)"; export PATH="$A/jdk/bin:$PATH"
VC=${1:-1}; VN=${2:-1.0}
rm -rf build && mkdir -p build/gen build/cls build/dex
"$BT/aapt2.exe" compile --dir src/res -o build/res.zip
"$BT/aapt2.exe" link -o build/base.apk -I "$(cygpath -w $JAR)" --manifest ${MANIFEST:-src/AndroidManifest.xml} --java build/gen \
  --min-sdk-version 26 --target-sdk-version 34 --version-code "$VC" --version-name "$VN" build/res.zip
javac -Xlint:-options --release 8 -encoding UTF-8 -classpath "$(cygpath -w $JAR)" -d build/cls \
  $(find src/java build/gen -name '*.java')
"$BT/d8.bat" --release --min-api 26 --lib "$(cygpath -w $JAR)" --output build/dex $(find build/cls -name '*.class')
python -c "import zipfile,sys; z=zipfile.ZipFile('build/base.apk','a'); z.write('build/dex/classes.dex','classes.dex'); z.close()"
"$BT/zipalign.exe" -f 4 build/base.apk build/aligned.apk
KS=$A/vidjet.keystore; PW=$(cat $A/vidjet.pass)
"$BT/apksigner.bat" sign --ks "$(cygpath -w $KS)" --ks-pass "pass:$PW" --v4-signing-enabled false --out ${OUT:-yuksalish_vidjet.apk} build/aligned.apk
"$BT/apksigner.bat" verify ${OUT:-yuksalish_vidjet.apk} && ls -l ${OUT:-yuksalish_vidjet.apk}
