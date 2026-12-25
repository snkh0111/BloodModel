@echo off
setlocal
set "PATH=%~dp0.tools\bin;%~dp0.tools\llvm\bin;%PATH%"
set "BLOOD_CC=%~dp0.tools\llvm\bin\clang.exe"
pushd "%~dp0" || exit /b 1
blood --version && blood check && blood lint && blood test --engine vm && blood test && blood run equipment.main && blood run supplier.main && blood run sustainability.main
set "result=%errorlevel%"
popd
exit /b %result%
