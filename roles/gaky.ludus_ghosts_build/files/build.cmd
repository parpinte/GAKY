@echo off
REM build.cmd — build the patched GHOSTS Windows client (tag v9.0.0) on GK-BUILD01.
REM Reconstructed from the ghosts-tier3-source-fixes memory build recipe.
REM Produces the only two first-party assemblies that change: ghosts.exe + ghosts.domain.dll.
REM Usage: build.cmd <REPO_ROOT>    (REPO_ROOT contains src\, global.json is written there)
setlocal enabledelayedexpansion
set REPO=%~1
if "%REPO%"=="" ( echo REPO_ROOT arg required & exit /b 2 )
set SRC=%REPO%\src
set PROJ=%SRC%\Ghosts.Client.Windows\Ghosts.Client.Windows.csproj

REM --- locate MSBuild from VS2022 via vswhere ---
set VSWHERE="%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
for /f "usebackq tokens=*" %%i in (`%VSWHERE% -latest -requires Microsoft.Component.MSBuild -find MSBuild\**\Bin\MSBuild.exe`) do set MSBUILD=%%i
if not defined MSBUILD ( echo MSBuild not found - is VS2022 installed? & exit /b 3 )
echo Using MSBuild: %MSBUILD%

REM --- 1. NuGet restore for the net462 packages.config project ---
nuget restore "%SRC%\Ghosts.Client.Windows\packages.config" -PackagesDirectory "%SRC%\packages"
if errorlevel 1 ( echo nuget restore failed & exit /b 4 )

REM --- 2. dotnet restore for the SDK-style ProjectReferences (Ghosts.Domain, Ghosts.Animator) ---
REM    (skipping this gives NETSDK1004: Assets file project.assets.json not found)
dotnet restore "%SRC%\Ghosts.Domain\Ghosts.Domain.csproj"
dotnet restore "%SRC%\Ghosts.Animator\Ghosts.Animator.csproj"

REM --- 3. Build Release ---
"%MSBUILD%" "%PROJ%" /p:Configuration=Release /p:Platform=AnyCPU /m
if errorlevel 1 ( echo MSBuild failed & exit /b 5 )

REM --- report the two artifacts ---
set OUT=%SRC%\Ghosts.Client.Windows\bin\Release
echo BUILT:
dir "%OUT%\ghosts.exe" "%OUT%\ghosts.domain.dll"
endlocal
