#!/usr/bin/env bash
set -euo pipefail

if [[ "$(uname -s)" != Darwin ]]; then
  echo "An Apple Xcode toolchain on macOS is required to build the iOS binary." >&2
  exit 2
fi
command -v xcodebuild >/dev/null

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
destination="${1:-$root/.local/ios-release}"
mkdir -p "$destination"
out="$(cd "$destination" && pwd)"
work="$(mktemp -d "${TMPDIR:-/tmp}/kobi-ipa.XXXXXXXX")"
trap 'rm -rf "$work"' EXIT

xcodebuild -project "$root/ios/CanhNoi.xcodeproj" \
  -scheme CanhNoi -configuration Release -destination 'generic/platform=iOS' \
  -derivedDataPath "$work/derived" CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build

app="$work/derived/Build/Products/Release-iphoneos/CanhNoi.app"
plist="$app/Info.plist"
plist_value() { /usr/libexec/PlistBuddy -c "Print $1" "$plist"; }
[[ "$(plist_value :CFBundleIdentifier)" == local.canhnoi.monitor ]]
[[ "$(plist_value :CFBundleDisplayName)" == KoBi ]]
[[ "$(plist_value :CFBundleSupportedPlatforms:0)" == iPhoneOS ]]
executable="$(plist_value :CFBundleExecutable)"
version="$(plist_value :CFBundleShortVersionString)"
build="$(plist_value :CFBundleVersion)"
[[ "$executable" == CanhNoi ]]
xcrun lipo "$app/$executable" -verify_arch arm64

mkdir -p "$work/package/Payload"
ditto "$app" "$work/package/Payload/CanhNoi.app"
plutil -convert xml1 "$work/package/Payload/CanhNoi.app/Info.plist"
(cd "$work/package" && zip -q -r -X "$work/KoBi.ipa" Payload)
unzip -tq "$work/KoBi.ipa"
(cd "$work" && shasum -a 256 KoBi.ipa > KoBi.ipa.sha256)
{
  printf 'display_name=KoBi\nbundle_id=local.canhnoi.monitor\nversion=%s\nbuild=%s\nsigning=unsigned\n' "$version" "$build"
  printf 'commit=%s\n' "$(git -C "$root" rev-parse HEAD 2>/dev/null || printf 'local-workspace')"
  xcodebuild -version
} > "$work/build-info.txt"
cp "$work/KoBi.ipa" "$work/KoBi.ipa.sha256" "$work/build-info.txt" "$out/"
printf 'Unsigned IPA ready: %s/KoBi.ipa\n' "$out"
