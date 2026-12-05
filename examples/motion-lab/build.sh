#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Builds Motion Lab for the iOS simulator into ./build/MotionLab.app, with no Xcode project: one Swift file and its
# Info.plist. Install it with `sim_app install` (or `xcrun simctl install booted build/MotionLab.app`).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out="$here/build/MotionLab.app"
mkdir -p "$out"
arch=$(uname -m)
sdk=$(xcrun --sdk iphonesimulator --show-sdk-path)
xcrun --sdk iphonesimulator swiftc -parse-as-library -O \
  -target "$arch-apple-ios17.0-simulator" -sdk "$sdk" \
  "$here/MotionLab.swift" -o "$out/MotionLab"
cp "$here/Info.plist" "$out/Info.plist"
echo "$out"
