# 스토어용 포장. 올릴 때마다 -Version을 높인다.
#   dist\DeskCalendar.msix       파트너 센터에 제출할 것. 서명이 없어 이대로는 설치되지 않는다
#   dist\DeskCalendar-test.msix  이 PC에서 시험할 것(관리자): Add-AppxPackage dist\DeskCalendar-test.msix -AllowUnsigned
# 필요한 것: pyinstaller, winrt-Windows.ApplicationModel, winrt-Windows.Foundation, Windows SDK
param(
    # 아래 넷은 파트너 센터 '제품 ID' 화면의 값과 같아야 한다
    [string]$Name = 'Conda.64470F99BEF7A',
    [string]$Publisher = 'CN=D50CF88B-A645-4EEE-B1BA-FADD54CE2B53',
    [string]$PublisherName = 'Conda',
    [string]$Title = '바탕화면 일정 달력',
    [string]$Version = '1.0.1.0'        # 스토어 규칙: 마지막 자리는 0
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$makeappx = Get-Item 'C:\Program Files (x86)\Windows Kits\10\bin\*\x64\makeappx.exe' | Select-Object -Last 1
if (-not $makeappx) { throw 'Windows SDK가 없습니다' }
$app = "$PSScriptRoot\build\msix\DeskCalendar"
New-Item -ItemType Directory -Force build, dist | Out-Null

py -3.14 -c "from PySide6.QtWidgets import QApplication; a = QApplication([]); import main; assert main.make_icon().pixmap(64, 64).save('build/icon.ico')"
if ($LASTEXITCODE) { throw '아이콘 생성 실패' }
py -3.14 -m PyInstaller --noconfirm --onedir --windowed --name DeskCalendar `
    --icon "$PSScriptRoot\build\icon.ico" --add-data "$PSScriptRoot\pictures;pictures" --add-data "$PSScriptRoot\notices.txt;." --specpath build --distpath build\msix `
    --hidden-import winrt.windows.foundation `
    --exclude-module PyQt5 --exclude-module numpy --exclude-module PIL --exclude-module pandas `
    --exclude-module tkinter --exclude-module lxml --log-level WARN main.py
if ($LASTEXITCODE) { throw '빌드 실패' }

New-Item -ItemType Directory -Force "$app\Assets" | Out-Null
py -3.14 -c "from PySide6.QtWidgets import QApplication; a = QApplication([]); import main; assert all(main.make_icon(n).pixmap(n, n).save(f'build/msix/DeskCalendar/Assets/{n}.png') for n in (44, 50, 150))"
if ($LASTEXITCODE) { throw '아이콘 생성 실패' }

$x = { param($s) [Security.SecurityElement]::Escape($s) }
@"
<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
         xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
         xmlns:desktop="http://schemas.microsoft.com/appx/manifest/desktop/windows10"
         xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
         IgnorableNamespaces="uap desktop rescap">
  <Identity Name="$(& $x $Name)" Publisher="$(& $x $Publisher)" Version="$Version" ProcessorArchitecture="x64"/>
  <Properties>
    <DisplayName>$(& $x $Title)</DisplayName>
    <PublisherDisplayName>$(& $x $PublisherName)</PublisherDisplayName>
    <Logo>Assets\50.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.19041.0" MaxVersionTested="10.0.26100.0"/>
  </Dependencies>
  <Resources><Resource Language="ko-KR"/></Resources>
  <Applications>
    <Application Id="App" Executable="DeskCalendar.exe" EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements DisplayName="$(& $x $Title)" Description="바탕화면에 깔아 두고 쓰는 달력"
                          BackgroundColor="transparent" Square150x150Logo="Assets\150.png" Square44x44Logo="Assets\44.png"/>
      <Extensions>
        <desktop:Extension Category="windows.startupTask" Executable="DeskCalendar.exe" EntryPoint="Windows.FullTrustApplication">
          <desktop:StartupTask TaskId="DeskCalendar" Enabled="false" DisplayName="$(& $x $Title)"/>
        </desktop:Extension>
      </Extensions>
    </Application>
  </Applications>
  <Capabilities><rescap:Capability Name="runFullTrust"/></Capabilities>
</Package>
"@ | Out-File "$app\AppxManifest.xml" -Encoding utf8
& $makeappx.FullName pack /o /d $app /p dist\DeskCalendar.msix | Out-Null
if ($LASTEXITCODE) { throw '포장 실패' }
$test = [IO.File]::ReadAllText("$app\AppxManifest.xml").Replace("Name=`"$(& $x $Name)`"", 'Name="DeskCalendar.MsixTest"').Replace("Publisher=`"$(& $x $Publisher)`"",
    'Publisher="CN=DeskCalendarTest, OID.2.25.311729368913984317654407730594956997722=1"')
[IO.File]::WriteAllText("$app\AppxManifest.xml", $test)
& $makeappx.FullName pack /o /d $app /p dist\DeskCalendar-test.msix | Out-Null
if ($LASTEXITCODE) { throw '시험용 포장 실패' }
Get-Item dist\DeskCalendar*.msix | Select-Object Name, @{n='MB'; e={[math]::Round($_.Length / 1MB)}}
