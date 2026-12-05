#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Build the sample for the simulator, Debug (inspectable), into build/WebViewApp.app; then:
#   xcrun simctl install <udid> build/WebViewApp.app && xcrun simctl launch <udid> dev.simmirror.example.webview
set -eu
cd "$(dirname "$0")"
app=build/WebViewApp.app
mkdir -p "$app"
cp WebViewApp/Info.plist "$app/Info.plist"
xcrun --sdk iphonesimulator swiftc -D DEBUG -Onone \
  -target "$(uname -m)-apple-ios17.0-simulator" \
  -o "$app/WebViewApp" WebViewApp/main.swift
codesign --force --sign - "$app" >/dev/null
echo "$app"
