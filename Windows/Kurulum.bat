@echo off
setlocal
cd /d "%~dp0.."
set "PROJECT_DIR=%CD%"

echo === FortiVPN Auto-Connect setup ===

where python >nul 2>nul
if %errorlevel%==0 (
    set "PYLAUNCH=python"
) else (
    where py >nul 2>nul
    if %errorlevel%==0 (
        set "PYLAUNCH=py"
    ) else (
        set "PYLAUNCH="
    )
)

if defined PYLAUNCH goto py_found

echo.
echo Python bulunamadi.
set /p PYDL="Otomatik kurulsun mu? (Y/N): "
if /i "%PYDL%"=="Y" call :install_python

:py_found
if not defined PYLAUNCH (
    echo.
    echo HATA: Python bulunamadi ya da otomatik kurulum basarisiz oldu.
    echo Elle kurun: https://www.python.org/downloads/
    echo Kurulum sirasinda "Add Python to PATH" kutucugunu isaretleyin, sonra bu betigi tekrar calistirin.
    echo.
    pause
    exit /b 1
)

"%PYLAUNCH%" -c "import sys; sys.exit(0 if sys.version_info>=(3,8) else 1)" >nul 2>nul
if errorlevel 1 (
    echo.
    echo UYARI: Python 3.8+ onerilir, mevcut surum daha eski olabilir:
    "%PYLAUNCH%" --version
)

echo.
echo --- Python bagimliliklari ---
"%PYLAUNCH%" -m pip install --upgrade pip
if errorlevel 1 echo UYARI: pip guncellenemedi, devam ediliyor.

"%PYLAUNCH%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo Normal kurulum basarisiz oldu, --user ile tekrar deneniyor...
    "%PYLAUNCH%" -m pip install --user -r requirements.txt
    if errorlevel 1 (
        echo.
        echo HATA: bagimliliklar kurulamadi. Yukaridaki pip hatasina bakin.
        pause
        exit /b 1
    )
)

if not exist ".env" (
    copy /y ".env.example" ".env" >nul
    echo .env dosyasi olusturuldu - VPN_SERVER / VPN_USER / VPN_PASS / IMAP_* alanlarini duzenleyin.
)

echo.
echo --- openconnect (VPN istemcisi) ---
set "OCINSTALL="
where openconnect >nul 2>nul
if %errorlevel%==0 goto oc_ok
if exist "%ProgramFiles%\OpenConnect\openconnect.exe" goto oc_ok
if exist "%ProgramFiles(x86)%\OpenConnect\openconnect.exe" goto oc_ok

set "OCURL=https://gitlab.com/openconnect/openconnect/-/jobs/artifacts/v9.21/raw/openconnect-installer-MinGW64-GnuTLS.exe?job=MinGW64%%2FGnuTLS"
set "OCEXE=%TEMP%\openconnect-installer.exe"
echo openconnect kurulu degil.
echo Resmi installer indirilecek (openconnect v9.21, ~3.4 MB, wintun surucusu dahil):
echo   %OCURL%
set /p OCDL="Indirilip kurulsun mu? (Y/N): "
if /i not "%OCDL%"=="Y" goto oc_skip

if exist "%OCEXE%" del /f /q "%OCEXE%" >nul 2>nul
echo Indiriliyor...
powershell -NoProfile -Command "try{Invoke-WebRequest -UseBasicParsing -Uri $env:OCURL -OutFile $env:OCEXE; exit 0}catch{Write-Host $_; exit 1}"
if errorlevel 1 ( echo Indirme basarisiz oldu. & goto oc_skip )
if not exist "%OCEXE%" ( echo Indirme basarisiz oldu - dosya olusmadi. & goto oc_skip )

for %%F in ("%OCEXE%") do set "OCSIZE=%%~zF"
if %OCSIZE% LSS 100000 ( echo Indirilen dosya cok kucuk ^(%OCSIZE% byte^), bozuk olabilir. & goto oc_skip )
echo Dosya boyutu: %OCSIZE% byte

set "OCHASH="
for /f "tokens=* delims=" %%H in ('certutil -hashfile "%OCEXE%" SHA256 ^| findstr /v /i "hash certutil"') do if not defined OCHASH set "OCHASH=%%H"
if defined OCHASH (
    echo SHA256: %OCHASH%
    echo   ^(gitlab.com/openconnect/openconnect/-/pipelines uzerinden dogrulayabilirsiniz^)
)

rem Installer yonetici yetkisi ister (wintun surucusu). Burada dogrudan calistirmak
rem UAC'yi arka planda acabiliyor; bunun yerine asagidaki yonetici adiminda
rem gorev kaydi ile birlikte TEK UAC ile kurulur.
set "OCINSTALL=1"
echo Indirme tamam. Kurulum asagidaki yonetici adiminda yapilacak.
goto oc_done

:oc_skip
echo openconnect atlandi. Daha sonra kurup .env icinde OPENCONNECT_EXE ile yolunu belirtebilirsiniz.
goto oc_done
:oc_ok
echo openconnect zaten kurulu.
:oc_done

echo.
echo --- Yonetici adimi (UAC yalnizca simdi, bir kez istenecek) ---
if defined OCINSTALL echo   - openconnect kurulacak (wintun surucusu dahil)
echo   - FortiVPN-AutoConnect gorevi kaydedilecek
echo   UAC penceresi arkada kalirsa gorev cubugunda yanip sonen simgeye tiklayin.
set "PYEXE="
"%PYLAUNCH%" -c "import sys;print(sys.executable)" > "%TEMP%\fv_pyexe.txt" 2>nul
if exist "%TEMP%\fv_pyexe.txt" (
    set /p PYEXE=<"%TEMP%\fv_pyexe.txt"
    del /f /q "%TEMP%\fv_pyexe.txt" >nul 2>nul
)
set "TASKOK=0"
set "PSARGS="
if defined PYEXE set PSARGS=-PythonExe "%PYEXE%" -ProjectDir "%PROJECT_DIR%"
if defined OCINSTALL set PSARGS=%PSARGS% -OpenConnectInstaller "%OCEXE%"
if defined PSARGS (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%PROJECT_DIR%\Windows\register_task.ps1" %PSARGS%
    if defined PYEXE if not errorlevel 1 set "TASKOK=1"
)
if defined OCINSTALL (
    if exist "%ProgramFiles%\OpenConnect\openconnect.exe" (
        echo openconnect kuruldu.
    ) else (
        echo NOT: openconnect kurulumu tamamlanmadi - .env icinde OPENCONNECT_EXE ile yolu belirtin ya da Kurulum.bat'i tekrar calistirin.
    )
)
if "%TASKOK%"=="0" echo UYARI: gorev kaydedilemedi, kisayol her acilista UAC isteyecek.

echo.
echo --- Masaustu kisayolu ---
rem Konsolsuz pythonw.exe'yi acan, uygulama simgeli bir FortiVPN.lnk. Uygulama
rem yonetici degilse yukaridaki gorevi kendisi tetikler (core\elevation.py).
rem Eski surumlerin biraktigi FortiVPN_Baslat.bat silinir.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference = 'Stop';" ^
  "$py = if ($env:PYEXE) { $env:PYEXE } else { (Get-Command $env:PYLAUNCH).Source };" ^
  "$w = @('pythonw.exe', 'pyw.exe') | ForEach-Object { Join-Path (Split-Path $py) $_ } | Where-Object { Test-Path $_ } | Select-Object -First 1;" ^
  "if (-not $w) { $w = $py };" ^
  "$desktop = [Environment]::GetFolderPath('Desktop');" ^
  "foreach ($d in @($desktop, (Join-Path $env:USERPROFILE 'Desktop'))) { Remove-Item (Join-Path $d 'FortiVPN_Baslat.bat') -Force -ErrorAction SilentlyContinue };" ^
  "$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desktop 'FortiVPN.lnk'));" ^
  "$lnk.TargetPath = $w; $lnk.Arguments = '\"' + (Join-Path $env:PROJECT_DIR 'main.py') + '\"';" ^
  "$lnk.WorkingDirectory = $env:PROJECT_DIR; $lnk.IconLocation = (Join-Path $env:PROJECT_DIR 'Windows\FortiVPN.ico');" ^
  "$lnk.Description = 'FortiVPN Auto-Connect'; $lnk.Save();" ^
  "Write-Host ('Kisayol olusturuldu: ' + $lnk.FullName)"
if errorlevel 1 echo UYARI: masaustu kisayolu olusturulamadi. Bu klasorde 'python main.py' ile baslatabilirsiniz.

echo.
echo Kurulum tamamlandi. Sonraki adimlar:
echo   1) .env dosyasini VPN ve IMAP bilgilerinizle doldurun
echo   2) Masaustundeki 'FortiVPN' kisayoluna cift tiklayin
echo      (veya bu klasorde 'python main.py' calistirin)
echo      Kurulumda bir kez UAC onayi verildiyse kisayol artik UAC sormaz.
echo.
pause
exit /b 0

:install_python
where winget >nul 2>nul
if %errorlevel%==0 (
    echo winget ile Python 3.12 kuruluyor...
    winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements
    if not errorlevel 1 goto :py_refresh
    echo winget kurulumu basarisiz oldu, resmi installer denenecek...
)

set "PYURL=https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe"
set "PYEXE=%TEMP%\python-installer.exe"
if exist "%PYEXE%" del /f /q "%PYEXE%" >nul 2>nul
echo Python installer indiriliyor...
echo   %PYURL%
powershell -NoProfile -Command "try{Invoke-WebRequest -UseBasicParsing -Uri $env:PYURL -OutFile $env:PYEXE; exit 0}catch{Write-Host $_; exit 1}"
if errorlevel 1 ( echo Indirme basarisiz oldu. & exit /b 1 )
if not exist "%PYEXE%" ( echo Indirme basarisiz oldu - dosya olusmadi. & exit /b 1 )

for %%F in ("%PYEXE%") do set "PYSIZE=%%~zF"
if %PYSIZE% LSS 10000000 ( echo Indirilen dosya cok kucuk ^(%PYSIZE% byte^), bozuk olabilir. & exit /b 1 )

echo Kuruluyor (sessiz kurulum, birkac dakika surebilir)...
"%PYEXE%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1
if errorlevel 1 ( echo Python kurulumu basarisiz oldu. & exit /b 1 )

:py_refresh
for /f "tokens=2,*" %%A in ('reg query "HKCU\Environment" /v Path 2^>nul') do set "USERPATH=%%B"
for /f "tokens=2,*" %%A in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do set "SYSPATH=%%B"
if defined SYSPATH if defined USERPATH call set "PATH=%SYSPATH%;%USERPATH%"

where python >nul 2>nul
if %errorlevel%==0 ( set "PYLAUNCH=python" & exit /b 0 )
where py >nul 2>nul
if %errorlevel%==0 ( set "PYLAUNCH=py" & exit /b 0 )

for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do if exist "%%D\python.exe" set "PYLAUNCH=%%D\python.exe"
for /d %%D in ("%ProgramFiles%\Python3*") do if exist "%%D\python.exe" set "PYLAUNCH=%%D\python.exe"
exit /b 0
