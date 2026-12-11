#Requires -Version 5.1

[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($env:OS -ne 'Windows_NT') {
    throw 'This release script requires Windows.'
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$target = 'x86_64-pc-windows-msvc'
$configPath = Join-Path $projectRoot 'src-tauri/tauri.conf.json'
$config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
$releaseDir = Join-Path $projectRoot 'release'
$appExecutable = 'denyed.exe'
$setupName = '{0}_{1}_x64-setup.exe' -f $config.productName, $config.version
$zipName = '{0}_{1}_x64-portable.zip' -f $config.productName, $config.version

$cargo = (Get-Command cargo.exe -CommandType Application -TotalCount 1).Source
$npm = (Get-Command npm.cmd -CommandType Application -TotalCount 1).Source
$tar = Join-Path ([Environment]::SystemDirectory) 'tar.exe'
$resourceFolders = @('themes', 'plugins')

$staging = $null
Push-Location -LiteralPath $projectRoot
try {
    Push-Location -LiteralPath (Join-Path $projectRoot 'src-tauri')
    try {
        $metadataJson = & $cargo metadata --format-version 1 --no-deps --manifest-path Cargo.toml
        if ($LASTEXITCODE -ne 0) { throw "Cargo metadata failed (exit $LASTEXITCODE)." }
    } finally {
        Pop-Location
    }

    $metadata = $metadataJson | ConvertFrom-Json
    $buildDir = Join-Path $metadata.target_directory "$target/release"

    & $npm run tauri -- build --target $target --bundles nsis --ci
    if ($LASTEXITCODE -ne 0) { throw "Tauri release build failed (exit $LASTEXITCODE)." }

    $binary = Get-Item -LiteralPath (Join-Path $buildDir $appExecutable)
    $setup = Get-Item -LiteralPath (Join-Path $buildDir "bundle/nsis/$setupName")
    if ($binary.Length -le 0 -or $setup.Length -le 0) {
        throw 'Tauri emitted an empty release executable.'
    }

    $stagingName = 'denyed-release-' + [Guid]::NewGuid().ToString('N')
    $tempRoot = (Get-Item -LiteralPath ([IO.Path]::GetTempPath())).FullName
    $staging = New-Item -ItemType Directory -Path (Join-Path $tempRoot $stagingName)
    $portable = New-Item -ItemType Directory -Path (Join-Path $staging.FullName 'portable')
    Copy-Item -LiteralPath $binary.FullName -Destination $portable.FullName
    foreach ($folder in $resourceFolders) {
        Copy-Item -LiteralPath (Join-Path $projectRoot $folder) -Destination (Join-Path $portable.FullName $folder) -Recurse
    }
    New-Item -ItemType File -Path (Join-Path $portable.FullName 'portable.flag') | Out-Null
    Copy-Item -LiteralPath $setup.FullName -Destination $staging.FullName

    & $tar -a -cf (Join-Path $staging.FullName $zipName) -C $portable.FullName $appExecutable portable.flag @resourceFolders
    if ($LASTEXITCODE -ne 0) { throw "Portable ZIP creation failed (exit $LASTEXITCODE)." }

    $artifactNames = @($setupName, $zipName)
    $checksums = foreach ($name in $artifactNames) {
        $hash = Get-FileHash -LiteralPath (Join-Path $staging.FullName $name) -Algorithm SHA256
        '{0}  {1}' -f $hash.Hash.ToLowerInvariant(), $name
    }
    $manifestName = 'SHA256SUMS.txt'
    $manifestPath = Join-Path $staging.FullName $manifestName
    [IO.File]::WriteAllText($manifestPath, ($checksums -join "`n") + "`n", [Text.Encoding]::ASCII)

    New-Item -ItemType Directory -Path $releaseDir -Force | Out-Null
    foreach ($name in $artifactNames + $manifestName) {
        Copy-Item -LiteralPath (Join-Path $staging.FullName $name) -Destination (Join-Path $releaseDir $name) -Force
    }
    Write-Output "Release written to $releaseDir"
} finally {
    Pop-Location
    if ($null -ne $staging) {
        $resolvedStaging = Get-Item -LiteralPath $staging.FullName
        $expectedStaging = Join-Path $tempRoot $stagingName
        if ($resolvedStaging.FullName -eq $expectedStaging -and
            -not ($resolvedStaging.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            Remove-Item -LiteralPath $resolvedStaging.FullName -Recurse -Force
        }
    }
}
