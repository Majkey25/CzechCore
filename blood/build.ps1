#Requires -Version 7.3
param([switch]$Check)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$llvm = "$env:ANDROID_HOME\ndk\28.2.13676358\toolchains\llvm\prebuilt\windows-x86_64\bin"
$env:BLOOD_CC = "$llvm\clang.exe"
$env:BLOOD_WASM_LD = "$llvm\wasm-ld.exe"
$env:BLOOD_CPU = 'generic'

Push-Location $PSScriptRoot
try {
    if ((blood --version) -notmatch '^blood 0\.0\.23 ') { throw 'Expected Blood 0.0.23' }
    blood test --engine vm
    blood check
    blood lint
    $module = '../src/czechcore/align.wasm'
    $output = if ($Check) { '../build/align.wasm' } else { $module }
    if ($Check) { New-Item -ItemType Directory -Force ../build | Out-Null }
    blood build align --target wasm32 --release --emit cdylib -o $output
    if ($Check -and (Get-FileHash $output).Hash -ne (Get-FileHash $module).Hash) {
        throw 'Packaged alignment module differs from the rebuild'
    }
} finally {
    Pop-Location
}
