@echo off
rem STEEL FRONT release build. Requires Python 3.12 and STEEL_FRONT_release_private.pem in this folder.
python prepare_release.py --key STEEL_FRONT_release_private.pem || goto :error
python -m PyInstaller --noconfirm --onefile --name STEEL_FRONT main.py || goto :error
python sign_release.py --exe dist\STEEL_FRONT.exe --private-key STEEL_FRONT_release_private.pem --version-file version.json --out dist\release.json || goto :error
echo Build complete: dist\STEEL_FRONT.exe + dist\release.json
exit /b 0
:error
echo Build failed.
exit /b 1
