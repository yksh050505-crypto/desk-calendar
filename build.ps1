# exe 만들기: dist\바탕화면달력.exe
# 쓰던 달력이 켜져 있으면 덮어쓸 수 없으니 끄거나 -Out 으로 다른 폴더를 준다.
param([string]$Out = 'dist')
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force build | Out-Null
py -3.14 -c "from PySide6.QtWidgets import QApplication; a = QApplication([]); import main; assert main.make_icon().pixmap(64, 64).save('build/icon.ico')"
if ($LASTEXITCODE) { throw '아이콘 생성 실패' }
py -3.14 -m PyInstaller --noconfirm --onefile --windowed --name '바탕화면달력' `
    --icon "$PSScriptRoot\build\icon.ico" --add-data "$PSScriptRoot\pictures;pictures" --add-data "$PSScriptRoot\notices.txt;." --specpath build --distpath $Out `
    --exclude-module PyQt5 --exclude-module numpy --exclude-module PIL --exclude-module pandas `
    --exclude-module tkinter --exclude-module lxml --log-level WARN main.py
if ($LASTEXITCODE) { throw '빌드 실패' }
Get-Item "$Out\바탕화면달력.exe" | Select-Object Name, @{n='MB'; e={[math]::Round($_.Length / 1MB)}}
