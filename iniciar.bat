@echo off
rem Reabre dentro de um cmd /k: assim a janela NUNCA fecha sozinha e qualquer erro fica visivel.
if defined CORTESPRO_JANELA goto inicio
set "CORTESPRO_JANELA=1"
cmd /k call "%~f0"
exit /b

:inicio
chcp 65001 >nul
title CortesPro
set "APPDIR=%~dp0"
cd /d "%APPDIR%"
echo.
echo  CortesPro - pasta: %APPDIR%
echo.

rem ---------------- a pasta precisa aceitar gravacao ----------------
echo teste> "%APPDIR%.teste_escrita" 2>nul
if not exist "%APPDIR%.teste_escrita" goto pasta_protegida
del /q "%APPDIR%.teste_escrita" >nul 2>nul
echo "%APPDIR%" | find /i "Program Files" >nul
if not errorlevel 1 goto pasta_protegida

rem ---------------- Python 64 bits, versao 3.10 a 3.13 ----------------
set "PY="
set "CHECK=%APPDIR%ferramentas\checar_python.py"
if exist ".venv\Scripts\python.exe" goto venv_existe

call :achar_python
if defined PY goto criar_venv
call :instalar_python
call :achar_python
if not defined PY goto sem_python

:criar_venv
echo [*] Usando Python: %PY%
echo [*] Primeira execucao: criando o ambiente do app...
"%PY%" -m venv .venv
if errorlevel 1 goto erro_venv
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
goto ffmpeg

:venv_existe
rem ambiente antigo criado com Python incompativel? apaga e recria
".venv\Scripts\python.exe" "%CHECK%" 2>nul | find ":" >nul
if not errorlevel 1 goto ffmpeg
echo [*] O ambiente antigo usa um Python incompativel, recriando...
rmdir /s /q .venv
goto inicio

rem ---------------- ffmpeg ----------------
:ffmpeg
if exist "%APPDIR%ffmpeg\bin\ffmpeg.exe" set "PATH=%APPDIR%ffmpeg\bin;%PATH%"
where ffmpeg >nul 2>nul
if not errorlevel 1 goto deps
call :baixar_ffmpeg
if exist "%APPDIR%ffmpeg\bin\ffmpeg.exe" set "PATH=%APPDIR%ffmpeg\bin;%PATH%"
where ffmpeg >nul 2>nul
if errorlevel 1 goto sem_ffmpeg

rem ---------------- dependencias ----------------
:deps
echo [*] Conferindo dependencias, na primeira vez demora alguns minutos...
".venv\Scripts\python.exe" -m pip install -r requirements.txt -q
if errorlevel 1 goto erro_pip
".venv\Scripts\python.exe" -m pip install -U yt-dlp -q

echo.
echo  CortesPro rodando em http://127.0.0.1:8765
echo  Deixe esta janela aberta. Para fechar o app, feche esta janela.
echo.
".venv\Scripts\python.exe" app.py
echo.
echo [!] O CortesPro parou. Se apareceu algum erro acima, mande um print.
goto fim


rem ================= rotinas =================

:achar_python
rem 1) Python que o proprio iniciar.bat instalou
set "CAND=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%CAND%" call :testar "%CAND%"
if defined PY exit /b
rem 2) launcher "py" do Windows
for %%v in (3.12 3.13 3.11 3.10) do if not defined PY for /f "delims=" %%i in ('py -%%v "%CHECK%" 2^>nul') do set "PY=%%i"
if defined PY exit /b
rem 3) "python" do PATH (ignora o atalho falso da Microsoft Store)
for /f "delims=" %%i in ('python "%CHECK%" 2^>nul') do set "PY=%%i"
exit /b

:testar
for /f "delims=" %%i in ('call "%~1" "%CHECK%" 2^>nul') do set "PY=%%i"
exit /b

:instalar_python
echo [*] Nao achei um Python 64 bits compativel. O Whisper e o OpenCV nao funcionam
echo     no Python 32 bits nem no 3.14/3.15 ainda.
echo [*] Instalando o Python 3.12 64 bits so pro seu usuario, sem mexer no que ja existe...
set "PYEXE=%TEMP%\python-3.12.10-amd64.exe"
curl.exe -L --fail --retry 3 -o "%PYEXE%" "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
if errorlevel 1 exit /b
"%PYEXE%" /quiet InstallAllUsers=0 PrependPath=0 Include_launcher=0 Include_test=0 Include_doc=0 Shortcuts=0
del /q "%PYEXE%" >nul 2>nul
exit /b

:baixar_ffmpeg
echo [*] Baixando o ffmpeg para a pasta do app, cerca de 100 MB, so na primeira vez...
set "FFZIP=%TEMP%\cortespro_ffmpeg.zip"
set "FFTMP=%TEMP%\cortespro_ffmpeg"
del /q "%FFZIP%" >nul 2>nul
curl.exe -L --fail --retry 3 -o "%FFZIP%" "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
if not errorlevel 1 goto extrair
echo [*] Servidor principal falhou, tentando o espelho no GitHub...
curl.exe -L --fail --retry 3 -o "%FFZIP%" "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
if errorlevel 1 exit /b
:extrair
echo [*] Extraindo o ffmpeg...
rmdir /s /q "%FFTMP%" >nul 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; Expand-Archive -LiteralPath $env:FFZIP -DestinationPath $env:FFTMP -Force; $bin = Get-ChildItem -LiteralPath $env:FFTMP -Recurse -Filter ffmpeg.exe | Select-Object -First 1; $dst = Join-Path $env:APPDIR 'ffmpeg\bin'; New-Item -ItemType Directory -Force -Path $dst | Out-Null; Copy-Item -Path (Join-Path $bin.DirectoryName '*') -Destination $dst -Force"
del /q "%FFZIP%" >nul 2>nul
rmdir /s /q "%FFTMP%" >nul 2>nul
if exist "%APPDIR%ffmpeg\bin\ffmpeg.exe" echo [*] ffmpeg pronto.
exit /b


rem ================= mensagens de erro =================

:pasta_protegida
echo [!] O CortesPro esta numa pasta protegida do Windows:
echo     %APPDIR%
echo     O app precisa criar arquivos na propria pasta, e o Windows bloqueia em "Program Files".
echo.
echo     Mova a pasta inteira do CortesPro para C:\CortesPro
echo     e abra o iniciar.bat de la.
goto fim

:sem_python
echo [!] Nao consegui instalar o Python automaticamente.
echo     Instale manualmente o Python 3.12 64 bits:
echo     https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe
echo     Na instalacao, marque "Add python.exe to PATH". Depois abra o iniciar.bat de novo.
goto fim

:sem_ffmpeg
echo.
echo [!] Nao consegui preparar o ffmpeg automaticamente.
echo     1. Baixe: https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip
echo     2. Abra o zip e copie a pasta "bin" para dentro de: %APPDIR%ffmpeg
echo     3. Deve ficar assim: %APPDIR%ffmpeg\bin\ffmpeg.exe
echo     4. Abra o iniciar.bat de novo.
goto fim

:erro_venv
echo [!] Nao consegui criar o ambiente Python na pasta do app.
echo     Confira se a pasta e C:\CortesPro e tente de novo.
goto fim

:erro_pip
echo [!] Falha ao instalar as dependencias. Confira a internet e tente de novo.
echo     Se repetir, mande um print desta janela.
goto fim

:fim
echo.
echo Pode fechar esta janela.
exit /b
