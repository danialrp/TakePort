#!/bin/zsh
set -eu
umask 077
cd "${0:A:h}"
app="$HOME/Applications/TakePort.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
mkdir -p state dist
swift design/Icon.swift
iconutil -c icns state/TakePort.iconset -o state/TakePort.icns
swiftc -warnings-as-errors -parse-as-library Panel.swift SendPhotos.swift Health.swift Review.swift ReviewMedia.swift ReviewBrowser.swift Management.swift Files.swift EditDesk.swift -framework AVKit -o state/TakePort.next
cp state/TakePort.icns "$app/Contents/Resources/TakePort.icns"
cp design/TakePort.png "$app/Contents/Resources/TakePortMark.png"
mv state/TakePort.next "$app/Contents/MacOS/TakePort"
python3 - "$app" <<'PY'
import sys,plistlib,pathlib
info=dict(CFBundleExecutable='TakePort',CFBundleName='TakePort',CFBundleIdentifier='com.danial.takeport',CFBundlePackageType='APPL',TakePortProjectRoot=str(pathlib.Path.cwd()),CFBundleVersion='16',CFBundleShortVersionString='2.1',CFBundleIconFile='TakePort.icns',LSMinimumSystemVersion='14.0',NSHighResolutionCapable=True,NSAppTransportSecurity=dict(NSAllowsLocalNetworking=True),CFBundleDevelopmentRegion="en",NSHumanReadableCopyright="by Danial Panah")
info['NSServices']=[dict(NSMenuItem={'default':'Send via TakePort'},NSMessage='sendViaTakePort',
                         NSPortName='TakePort',NSRequiredContext=dict(NSTextContent='FilePath'),NSSendTypes=['NSFilenamesPboardType','public.file-url'])]
(pathlib.Path(sys.argv[1])/'Contents/Info.plist').write_bytes(plistlib.dumps(info))
PY
codesign --force --sign - "$app"
codesign --verify --strict "$app"
touch "$app"

# Keep a signed build in the project without registering a second app in Spotlight.
ditto -c -k --keepParent "$app" dist/TakePort.zip
.venv/bin/python install_agent.py --render
