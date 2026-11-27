[CmdletBinding()]
param(
    [string]$Ipa,
    [string]$Checksum,
    [switch]$Json,
    [switch]$OpenSigner
)
$ErrorActionPreference = 'Stop'

function Get-PlistValue([System.Xml.XmlDocument]$Plist, [string]$Key) {
    return $Plist.SelectSingleNode("/plist/dict/key[.='$Key']/following-sibling::*[1]")
}

try {
    if (-not $Ipa) {
        if ($Json) { throw 'Pass -Ipa when using -Json.' }
        Add-Type -AssemblyName System.Windows.Forms
        $picker = New-Object Windows.Forms.OpenFileDialog
        $picker.Filter = 'KoBi IPA (*.ipa)|*.ipa'
        $picker.Title = 'Choose the KoBi app package'
        try {
            if ($picker.ShowDialog() -ne [Windows.Forms.DialogResult]::OK) { exit 2 }
            $Ipa = $picker.FileName
        } finally { $picker.Dispose() }
    }
    $file = Get-Item -LiteralPath $Ipa
    if ($file.PSIsContainer -or $file.Extension -ne '.ipa') { throw 'Choose a KoBi.ipa file.' }
    if (-not $Checksum) { $Checksum = $file.FullName + '.sha256' }
    $expected = (Get-Content -LiteralPath $Checksum -Raw -Encoding ASCII).Trim() -split '\s+'
    if ($expected[0] -notmatch '^[0-9a-fA-F]{64}$') { throw 'The checksum file is invalid.' }
    $hasher = [Security.Cryptography.SHA256]::Create()
    $inputStream = [IO.File]::OpenRead($file.FullName)
    try { $actual = [BitConverter]::ToString($hasher.ComputeHash($inputStream)).Replace('-', '') }
    finally { $inputStream.Dispose(); $hasher.Dispose() }
    if ($actual -ine $expected[0]) { throw 'The IPA SHA-256 does not match the build artifact.' }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($file.FullName)
    try {
        $bundles = @($archive.Entries | Where-Object { $_.FullName -cmatch '^Payload/[^/]+\.app/Info\.plist$' })
        if ($bundles.Count -ne 1 -or $bundles[0].Length -gt 262144) {
            throw 'Expected one app bundle with a bounded XML Info.plist from the KoBi build.'
        }
        $settings = New-Object System.Xml.XmlReaderSettings
        $settings.DtdProcessing = [System.Xml.DtdProcessing]::Ignore
        $settings.XmlResolver = $null
        $settings.MaxCharactersInDocument = 262144
        $plist = New-Object System.Xml.XmlDocument
        $plist.XmlResolver = $null
        $stream = $bundles[0].Open()
        try {
            $reader = [Xml.XmlReader]::Create($stream, $settings)
            try { $plist.Load($reader) } finally { $reader.Dispose() }
        } finally { $stream.Dispose() }

        $bundle = (Get-PlistValue $plist 'CFBundleIdentifier').InnerText
        $name = (Get-PlistValue $plist 'CFBundleExecutable').InnerText
        $platform = (Get-PlistValue $plist 'CFBundleSupportedPlatforms').SelectSingleNode('string')
        if ($bundle -cne 'local.canhnoi.monitor' -or $name -cne 'CanhNoi' -or $platform.InnerText -cne 'iPhoneOS') {
            throw 'This artifact is not the KoBi device build.'
        }
        $folder = $bundles[0].FullName -replace 'Info\.plist$', ''
        $executable = $archive.GetEntry($folder + $name)
        if ($null -eq $executable -or $executable.Length -lt 32) { throw 'The device executable is missing.' }
        $binary = New-Object IO.BinaryReader($executable.Open())
        try {
            $magic = $binary.ReadUInt32()
            $cpu = $binary.ReadUInt32()
            $null = $binary.ReadUInt32()
            $type = $binary.ReadUInt32()
            if ($magic -ne 4277009103 -or $cpu -ne 16777228 -or $type -ne 2) {
                throw 'Expected a thin arm64 Mach-O executable.'
            }
        } finally { $binary.Dispose() }
        if ($archive.GetEntry($folder + 'embedded.mobileprovision')) {
            throw 'Choose the unsigned build artifact produced by the KoBi workflow.'
        }
        $version = (Get-PlistValue $plist 'CFBundleShortVersionString').InnerText
        $build = (Get-PlistValue $plist 'CFBundleVersion').InnerText
        if ($version -notmatch '^\d+\.\d+(\.\d+)?$' -or $build -notmatch '^\d+(\.\d+){0,2}$') {
            throw 'The package version or build number is missing.'
        }
    } finally { $archive.Dispose() }

    $result = [ordered]@{ state = 'ready_for_signing'; bundle = $bundle; version = $version; build = $build; sha256 = $actual.ToLowerInvariant(); path = $file.FullName }
    if ($Json) {
        $result | ConvertTo-Json -Compress
    } else {
        Write-Host "Verified unsigned KoBi $version ($build)."
        Write-Host "IPA: $($file.FullName)"
        Write-Host 'In official iloader, connect and trust your iPhone, then choose Import IPA.'
        Write-Host 'After signing and installing, open KoBi and compare its version and build.'
    }
    if ($OpenSigner) { Start-Process 'https://github.com/nab138/iloader/releases' }
} catch {
    if ($Json) { [ordered]@{ state = 'blocked'; reason = $_.Exception.Message } | ConvertTo-Json -Compress }
    else { [Console]::Error.WriteLine($_.Exception.Message) }
    exit 1
}
