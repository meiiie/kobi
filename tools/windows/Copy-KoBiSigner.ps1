param([Parameter(Mandatory)][string]$Runtime)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$cache = Join-Path $env:TEMP 'kobi-signing-dependencies'
$null = [IO.Directory]::CreateDirectory($cache)

function Get-PinnedFile($Name, $Url, $Sha256) {
    $file = Join-Path $cache $Name
    if (!(Test-Path -LiteralPath $file -PathType Leaf) -or
        (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ine $Sha256) {
        $temporary = "$file.$([Guid]::NewGuid().ToString('N')).download"
        try {
            Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $temporary
            if ((Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash -ine $Sha256) {
                throw "Checksum mismatch: $Name"
            }
            Move-Item -LiteralPath $temporary -Destination $file -Force
        } finally {
            if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
        }
    }
    return $file
}

$extractor = Get-PinnedFile 'innoextract670.zip' 'https://github.com/UserUnknownFactor/innoextract_win/releases/download/670/innoextract670.zip' '79b69b9b1fcd98f42ccd4b245efdf6a03bcfb674ba6af482f5a46891c9ed4d14'
$installer = Get-PinnedFile 'iPASide-Setup-1.2.17-x64.exe' 'https://github.com/pwnapplehat/iPASide/releases/download/v1.2.17/iPASide-Setup-1.2.17-x64.exe' 'ceace445e0aacc2f10e5daf05d57e21a1acb63c1d6c78a9f0037fc5630bd2331'
$signerLicense = Get-PinnedFile 'LICENSE.iPASide' 'https://raw.githubusercontent.com/pwnapplehat/iPASide/v1.2.17/LICENSE' '0de4ee5e6e62289f00e7a28107d660e6e8e883e33fc02f15df5c8a74b6c89ee2'
$zsignLicense = Get-PinnedFile 'LICENSE.zsign' 'https://raw.githubusercontent.com/zhlynn/zsign/master/LICENSE' '57a50ade7eafe84091e7f97169e2c555980513e5d425ba8b21c76ce7458f602c'

$staging = Join-Path $env:TEMP ('ks-' + [Guid]::NewGuid().ToString('N').Substring(0, 8))
$null = [IO.Directory]::CreateDirectory($staging)
try {
    Expand-Archive -LiteralPath $extractor -DestinationPath (Join-Path $staging 'extractor')
    $extractorExe = Join-Path $staging 'extractor\innoextract.exe'
    & $extractorExe --extract --silent --include 'app\engine' --output-dir $staging $installer
    if ($LASTEXITCODE -ne 0) { throw 'Could not extract the signing runtime.' }
    $source = Join-Path $staging 'app\engine'
    $python = Join-Path $source 'python\python.exe'
    $version = (& $python -I -B -m ipaside_engine version --json) | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $version.version -ne '1.2.17') { throw 'Unexpected signing engine version.' }

    $destination = Join-Path $Runtime 'signer'
    if ([IO.Path]::GetPathRoot($source) -ieq [IO.Path]::GetPathRoot($destination)) {
        Move-Item -LiteralPath $source -Destination $destination
    } else {
        Copy-Item -LiteralPath $source -Destination $destination -Recurse
    }
    Copy-Item -LiteralPath $signerLicense,$zsignLicense -Destination $destination
} finally {
    if ([IO.Directory]::Exists($staging)) { Remove-Item -LiteralPath $staging -Recurse -Force }
}
