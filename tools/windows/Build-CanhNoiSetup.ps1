[CmdletBinding()]
param([string]$Destination, [string]$NodeArchive, [string]$IpaDirectory, [string]$AnalysisDirectory)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$project = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
if (-not $Destination) { $Destination = Join-Path $project '.local\releases' }
$destinationPath = [IO.Path]::GetFullPath($Destination)
$null = [IO.Directory]::CreateDirectory($destinationPath)
$nodeVersion = '24.22.3'
$archiveHash = 'E612AF99F626AB415EA225AF6BCE5C971FEB448CB5CAE250BB1C3FA50C5F7D9F'
$nodeHash = '86FC4785327DB5F5C7558DC6156C543B433C313E813A222E088086222AB4AFA6'
$nodeFolder = "node-v$nodeVersion-win-x64"
$buildId = [Guid]::NewGuid().ToString('N').Substring(0, 8)
$work = [IO.Path]::GetFullPath((Join-Path $env:TEMP ('kb-' + $buildId)))
$null = [IO.Directory]::CreateDirectory($work)
$temporary = Join-Path $destinationPath ('.kobi-setup-' + $buildId + '.zip')
$backup = Join-Path $destinationPath ('.kobi-setup-' + $buildId + '.prev.zip')
try {
    if (-not $NodeArchive) {
        $NodeArchive = Join-Path $work "$nodeFolder.zip"
        Invoke-WebRequest -UseBasicParsing -Uri "https://nodejs.org/dist/v$nodeVersion/$nodeFolder.zip" -OutFile $NodeArchive
    }
    if ((Get-FileHash -LiteralPath $NodeArchive -Algorithm SHA256).Hash -cne $archiveHash) {
        throw 'The Node.js archive did not match the pinned checksum.'
    }
    $stage = Join-Path $work 'KoBi-Setup'
    $runtime = Join-Path $stage 'runtime'
    $helpers = Join-Path $stage 'tools\windows'
    $null = [IO.Directory]::CreateDirectory($runtime)
    $null = [IO.Directory]::CreateDirectory($helpers)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead([IO.Path]::GetFullPath($NodeArchive))
    try {
        foreach ($name in @('node.exe', 'LICENSE')) {
            $entry = $zip.GetEntry("$nodeFolder/$name")
            if ($null -eq $entry) { throw "Missing Node.js release file: $name" }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $runtime $name))
        }
    } finally { $zip.Dispose() }
    if ((Get-FileHash -LiteralPath (Join-Path $runtime 'node.exe') -Algorithm SHA256).Hash -cne $nodeHash) {
        throw 'The Node.js executable did not match the pinned checksum.'
    }
    & (Join-Path $PSScriptRoot 'Copy-KoBiSigner.ps1') -Runtime $runtime

    if ($AnalysisDirectory) {
        foreach ($asset in @('kobi-model.exe', 'yamnet.tflite', 'movenet.tflite')) {
            if (!(Test-Path -LiteralPath (Join-Path $AnalysisDirectory $asset) -PathType Leaf)) { throw "Missing $asset" }
        }
        Copy-Item -LiteralPath $AnalysisDirectory -Destination (Join-Path $runtime 'analysis') -Recurse
    }
    foreach ($name in @('server.mjs', 'package.json', 'README.md', 'lib', 'web', 'design', 'docs')) {
        Copy-Item -LiteralPath (Join-Path $project $name) -Destination $stage -Recurse
    }
    Copy-Item -LiteralPath (Join-Path $project 'Setup-CanhNoi.cmd') -Destination (Join-Path $stage 'Setup-KoBi.cmd')
    foreach ($name in @('cry_yamnet.py', 'evaluate-cry.mjs', 'requirements-cry.txt')) {
        Copy-Item -LiteralPath (Join-Path $project "tools\$name") -Destination (Join-Path $stage 'tools')
    }
    foreach ($name in @('Start-CanhNoiLan.ps1', 'Test-CanhNoiIpa.ps1', 'CanhNoi-LAN.cmd', 'KoBi-Video.cmd', 'Kiem-tra-IPA.cmd', 'CanhNoiSetup-mark.png', 'kobi-signer.py')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $helpers
    }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'fonts') -Destination $helpers -Recurse

    $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $setupExe = Join-Path $stage 'KoBiSetup.exe'
    $setupIcon = Join-Path $PSScriptRoot 'CanhNoiSetup.ico'
    $setupMark = Join-Path $PSScriptRoot 'CanhNoiSetup-mark.png'
    $setupSource = Join-Path $PSScriptRoot 'CanhNoiSetup.cs'
    $setupManifest = Join-Path $PSScriptRoot 'KoBiSetup.manifest'
    $compilerOptions = @(
        '/nologo', '/target:winexe', '/platform:x64', '/optimize+', '/codepage:65001',
        '/reference:System.Windows.Forms.dll', '/reference:System.Drawing.dll', '/reference:System.Web.Extensions.dll',
        "/win32manifest:$setupManifest", "/win32icon:$setupIcon", "/resource:$setupMark,CanhNoi.Setup.Mark.png", "/out:$setupExe", $setupSource
    )
    & $csc @compilerOptions
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $setupExe -PathType Leaf)) {
        throw 'KoBi Setup did not build.'
    }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'KoBiSetup.exe.config') -Destination ($setupExe + '.config')

    if ($IpaDirectory) {
        $ipa = Join-Path $IpaDirectory 'KoBi.ipa'
        if (-not (Test-Path -LiteralPath $ipa -PathType Leaf)) { $ipa = Join-Path $IpaDirectory 'CanhNoi.ipa' }
        $verified = powershell.exe -NoProfile -File (Join-Path $PSScriptRoot 'Test-CanhNoiIpa.ps1') -Ipa $ipa -Json
        if ($LASTEXITCODE -ne 0) { throw 'The selected IPA did not pass Windows preflight.' }
        $metadata = $verified | ConvertFrom-Json
        if ($metadata.state -ne 'ready_for_signing') {
            throw 'The selected IPA did not pass Windows preflight.'
        }
        $ipaFolder = Join-Path $stage 'ios-package'
        $null = [IO.Directory]::CreateDirectory($ipaFolder)
        $packagedIpa = Join-Path $ipaFolder 'KoBi.ipa'
        Copy-Item -LiteralPath $ipa -Destination $packagedIpa
        if ((Get-FileHash -LiteralPath $packagedIpa -Algorithm SHA256).Hash -ine $metadata.sha256) { throw 'IPA changed during packaging.' }
        [IO.File]::WriteAllText($packagedIpa + '.sha256', "$($metadata.sha256)  KoBi.ipa`n", [Text.Encoding]::ASCII)
        Copy-Item -LiteralPath (Join-Path $IpaDirectory 'build-info.txt') -Destination $ipaFolder
    }

    $file = 'KoBi-Setup-Windows-x64.zip'
    [IO.Compression.ZipFile]::CreateFromDirectory($stage, $temporary, 'Optimal', $true)
    $final = Join-Path $destinationPath $file
    if ([IO.File]::Exists($final)) { [IO.File]::Replace($temporary, $final, $backup) }
    else { [IO.File]::Move($temporary, $final) }
    $hash = (Get-FileHash -LiteralPath $final -Algorithm SHA256).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText($final + '.sha256', "$hash  $file`n", [Text.Encoding]::ASCII)
    Write-Output $final
} finally {
    foreach ($tempPath in @($temporary, $backup)) {
        if ([IO.File]::Exists($tempPath)) { Remove-Item -LiteralPath $tempPath -Force }
    }
    if ([IO.Directory]::Exists($work)) { Remove-Item -LiteralPath $work -Recurse -Force }
}
