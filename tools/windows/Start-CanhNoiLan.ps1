[CmdletBinding()]
param(
    [string]$Ip,
    [ValidateRange(1024, 65535)][int]$Port = 8788,
    [string]$State = (Join-Path $env:LOCALAPPDATA 'CanhNoi\Lan'),
    [switch]$PrepareOnly,
    [switch]$OpenViewer,
    [switch]$ShowKeys,
    [switch]$Json,
    [switch]$AllowDisplaySleep
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security

function Enable-KoBiStayAwake([bool]$KeepDisplayOn) {
    if (-not ('KoBiStayAwake' -as [type])) {
        Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class KoBiStayAwake {
    private const uint ES_CONTINUOUS = 0x80000000u;
    private const uint ES_SYSTEM_REQUIRED = 0x00000001u;
    private const uint ES_DISPLAY_REQUIRED = 0x00000002u;
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern uint SetThreadExecutionState(uint esFlags);
    public static bool Enable(bool keepDisplay) {
        uint flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | (keepDisplay ? ES_DISPLAY_REQUIRED : 0u);
        return SetThreadExecutionState(flags) != 0u;
    }
    public static void Disable() {
        SetThreadExecutionState(ES_CONTINUOUS);
    }
}
"@
    }
    return [KoBiStayAwake]::Enable($KeepDisplayOn)
}

function Disable-KoBiStayAwake {
    if ('KoBiStayAwake' -as [type]) {
        [KoBiStayAwake]::Disable()
    }
}

function Test-PrivateIp([string]$Value) {
    $parsed = $null
    if ($Value -notmatch '^(?:[0-9]{1,3}\.){3}[0-9]{1,3}$' -or
        -not [Net.IPAddress]::TryParse($Value, [ref]$parsed) -or $parsed.ToString() -cne $Value) { return $false }
    $b = $parsed.GetAddressBytes()
    return $b[0] -eq 10 -or ($b[0] -eq 192 -and $b[1] -eq 168) -or
        ($b[0] -eq 172 -and $b[1] -ge 16 -and $b[1] -le 31)
}

function Get-PrivateAdapters {
    foreach ($adapter in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
        if ($adapter.OperationalStatus -ne 'Up') { continue }
        $properties = $adapter.GetIPProperties()
        $hasGateway = $false
        foreach ($gateway in $properties.GatewayAddresses) {
            if ($gateway.Address.AddressFamily -eq 'InterNetwork' -and $gateway.Address.ToString() -ne '0.0.0.0') {
                $hasGateway = $true
            }
        }
        foreach ($address in $properties.UnicastAddresses) {
            $value = $address.Address.ToString()
            if (Test-PrivateIp $value) {
                [pscustomobject]@{ Address = $value; HasGateway = $hasGateway }
            }
        }
    }
}

function New-Token([int]$Length = 32) {
    $bytes = New-Object byte[] $Length
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($bytes) } finally { $random.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function Write-ContentAtomic([string]$Path, [string]$Content) {
    $scratch = $Path + '.' + [Guid]::NewGuid().ToString('N') + '.tmp'
    $backup = $scratch + '.previous'
    try {
        [IO.File]::WriteAllText($scratch, $Content, (New-Object Text.UTF8Encoding($false)))
        if ([IO.File]::Exists($Path)) { [IO.File]::Replace($scratch, $Path, $backup) }
        else { [IO.File]::Move($scratch, $Path) }
    } finally {
        if ([IO.File]::Exists($scratch)) { [IO.File]::Delete($scratch) }
        if ([IO.File]::Exists($backup)) { [IO.File]::Delete($backup) }
    }
}

function Save-PrivateState([string]$Path, $Value) {
    $bytes = [Text.Encoding]::UTF8.GetBytes(($Value | ConvertTo-Json -Compress))
    $protected = [Security.Cryptography.ProtectedData]::Protect($bytes, $null, 'CurrentUser')
    Write-ContentAtomic $Path ([Convert]::ToBase64String($protected))
}

function Read-PrivateState([string]$Path) {
    $protected = [Convert]::FromBase64String([IO.File]::ReadAllText($Path))
    $bytes = [Security.Cryptography.ProtectedData]::Unprotect($protected, $null, 'CurrentUser')
    return ([Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json)
}

function New-Request([string]$Name, [Security.Cryptography.RSA]$Key) {
    $dn = [Security.Cryptography.X509Certificates.X500DistinguishedName]::new("CN=$Name")
    return [Security.Cryptography.X509Certificates.CertificateRequest]::new(
        $dn, $Key, [Security.Cryptography.HashAlgorithmName]::SHA256,
        [Security.Cryptography.RSASignaturePadding]::Pkcs1)
}

function New-RootState {
    $id = [Guid]::NewGuid().ToString('N')
    $name = 'KoBi LAN ' + $id.Substring(0, 8).ToUpperInvariant()
    $password = New-Token
    $key = [Security.Cryptography.RSACng]::new(3072)
    try {
        $request = New-Request $name $key
        $null = $request.CertificateExtensions.Add(
            [Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($true, $true, 0, $true))
        $usage = [Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyCertSign -bor
            [Security.Cryptography.X509Certificates.X509KeyUsageFlags]::CrlSign
        $null = $request.CertificateExtensions.Add(
            [Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new($usage, $true))
        $null = $request.CertificateExtensions.Add(
            [Security.Cryptography.X509Certificates.X509SubjectKeyIdentifierExtension]::new($request.PublicKey, $false))
        $now = [DateTimeOffset]::UtcNow
        $rootCert = $request.CreateSelfSigned($now.AddMinutes(-10), $now.AddYears(5))
        try {
            return [ordered]@{
                id = $id
                name = $name
                password = $password
                pfx = [Convert]::ToBase64String($rootCert.Export('Pfx', $password))
                sourceKey = New-Token
                watchKey = New-Token
                profileId = [Guid]::NewGuid().ToString()
                payloadId = [Guid]::NewGuid().ToString()
            }
        } finally { $rootCert.Dispose() }
    } finally { $key.Dispose() }
}

function New-LeafState($Root, [string]$Address) {
    $now = [DateTimeOffset]::UtcNow
    $expires = $now.AddDays(90)
    if ($expires.UtcDateTime -ge $Root.NotAfter.ToUniversalTime().AddDays(-1)) {
        throw 'The LAN root certificate is near expiry. Set up a new identity in a new state directory.'
    }
    $key = [Security.Cryptography.RSACng]::new(2048)
    try {
        $request = New-Request 'KoBi Camera' $key
        $null = $request.CertificateExtensions.Add(
            [Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($false, $false, 0, $true))
        $usage = [Security.Cryptography.X509Certificates.X509KeyUsageFlags]::DigitalSignature -bor
            [Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyEncipherment
        $null = $request.CertificateExtensions.Add(
            [Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new($usage, $true))
        $purposes = New-Object Security.Cryptography.OidCollection
        $null = $purposes.Add([Security.Cryptography.Oid]::new('1.3.6.1.5.5.7.3.1'))
        $null = $request.CertificateExtensions.Add(
            [Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]::new($purposes, $false))
        $san = New-Object Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder
        $san.AddIpAddress([Net.IPAddress]::Parse($Address))
        $null = $request.CertificateExtensions.Add($san.Build())
        $ski = $Root.Extensions['2.5.29.14'].RawData
        if ($ski.Length -ne 22 -or $ski[0] -ne 4 -or $ski[1] -ne 20) { throw 'Invalid LAN root key identifier.' }
        $authority = [byte[]](@(0x30, 0x16, 0x80, 0x14) + $ski[2..21])
        $null = $request.CertificateExtensions.Add(
            [Security.Cryptography.X509Certificates.X509Extension]::new('2.5.29.35', $authority, $false))
        $serial = [Guid]::NewGuid().ToByteArray()
        $serial[0] = $serial[0] -band 127
        $public = $request.Create($Root, $now.AddMinutes(-5), $expires, $serial)
        try {
            $leaf = [Security.Cryptography.X509Certificates.RSACertificateExtensions]::CopyWithPrivateKey($public, $key)
            try {
                $password = New-Token
                return [ordered]@{
                    ip = $Address
                    expires = $expires.ToString('o')
                    password = $password
                    pfx = [Convert]::ToBase64String($leaf.Export('Pfx', $password))
                }
            } finally { $leaf.Dispose() }
        } finally { $public.Dispose() }
    } finally { $key.Dispose() }
}

function Write-PhoneProfile([string]$Path, $Identity, $Root) {
    $der = [Convert]::ToBase64String($Root.Export('Cert'))
    Write-ContentAtomic $Path @"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
    <key>PayloadType</key><string>Configuration</string>
    <key>PayloadVersion</key><integer>1</integer>
    <key>PayloadIdentifier</key><string>local.canhnoi.lan.$($Identity.id)</string>
    <key>PayloadUUID</key><string>$($Identity.profileId)</string>
    <key>PayloadDisplayName</key><string>$($Identity.name)</string>
    <key>PayloadDescription</key><string>Trust anchor for your local KoBi server.</string>
    <key>PayloadContent</key><array><dict>
        <key>PayloadType</key><string>com.apple.security.root</string>
        <key>PayloadVersion</key><integer>1</integer>
        <key>PayloadIdentifier</key><string>local.canhnoi.lan.$($Identity.id).root</string>
        <key>PayloadUUID</key><string>$($Identity.payloadId)</string>
        <key>PayloadDisplayName</key><string>$($Identity.name)</string>
        <key>PayloadCertificateFileName</key><string>KoBi-LAN.cer</string>
        <key>PayloadContent</key><data>$der</data>
    </dict></array>
</dict></plist>
"@
}

try {
    if ($Json -and ($ShowKeys -or -not $PrepareOnly)) { throw 'Use -Json with -PrepareOnly, without -ShowKeys.' }
    if (-not $Ip -or -not $PrepareOnly) { $adapters = @(Get-PrivateAdapters) }
    if (-not $Ip) {
        $choices = @($adapters | Where-Object HasGateway | ForEach-Object Address | Sort-Object -Unique)
        if ($choices.Count -ne 1) { throw 'Specify the private IPv4 of your home adapter with -Ip.' }
        $Ip = $choices[0]
    }
    if (-not (Test-PrivateIp $Ip)) { throw 'Expected a private IPv4 address in the home LAN.' }
    if (-not $PrepareOnly -and $Ip -notin @($adapters | ForEach-Object { $_.Address })) {
        throw 'That IPv4 address is not assigned to this PC.'
    }

    $repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
    $stateDir = [IO.Path]::GetFullPath($State)
    $null = [IO.Directory]::CreateDirectory($stateDir)
    $lock = [IO.File]::Open((Join-Path $stateDir 'prepare.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    try {
        $identityFile = Join-Path $stateDir 'identity.dpapi'
        $leafFile = Join-Path $stateDir 'leaf.dpapi'
        $profile = Join-Path $stateDir 'KoBi-LAN.mobileconfig'
        $publicRoot = Join-Path $stateDir 'KoBi-LAN.cer'
        if (-not [IO.File]::Exists($identityFile)) { Save-PrivateState $identityFile (New-RootState) }
        $identity = Read-PrivateState $identityFile
        $flags = [Security.Cryptography.X509Certificates.X509KeyStorageFlags]::EphemeralKeySet
        $rootCertificate = [Security.Cryptography.X509Certificates.X509Certificate2]::new(
            [Convert]::FromBase64String($identity.pfx), $identity.password, $flags)
        try {
            $leaf = $null
            if ([IO.File]::Exists($leafFile)) { $leaf = Read-PrivateState $leafFile }
            if (-not $leaf -or $leaf.ip -cne $Ip -or $leaf.rootId -cne $identity.id -or
                [DateTimeOffset]::Parse($leaf.expires) -lt [DateTimeOffset]::UtcNow.AddDays(14)) {
                $newLeaf = New-LeafState $rootCertificate $Ip
                $newLeaf['rootId'] = $identity.id
                Save-PrivateState $leafFile $newLeaf
                $leaf = Read-PrivateState $leafFile
            }
            if (-not [IO.File]::Exists($profile)) { Write-PhoneProfile $profile $identity $rootCertificate }
            if (-not [IO.File]::Exists($publicRoot)) { [IO.File]::WriteAllBytes($publicRoot, $rootCertificate.Export('Cert')) }
            $leafObj = [Security.Cryptography.X509Certificates.X509Certificate2]::new(
                [Convert]::FromBase64String($leaf.pfx), $leaf.password, $flags)
            try {
                $sha = [Security.Cryptography.SHA256]::Create()
                try {
                    $leafFingerprint = ([BitConverter]::ToString($sha.ComputeHash($leafObj.Export('Cert'))) -replace '-', '').ToLowerInvariant()
                } finally { $sha.Dispose() }
            } finally { $leafObj.Dispose() }
        } finally { $rootCertificate.Dispose() }
    } finally { $lock.Dispose() }

    $url = "https://${Ip}:${Port}/"
    $setupUrl = "http://${Ip}:$($Port + 1)/setup"
    if ($Json) {
        [ordered]@{ state = 'prepared'; url = $url; setupUrl = $setupUrl; profile = $profile; windowsCertificate = $publicRoot; root = $identity.name; fingerprint = $leafFingerprint; expires = $leaf.expires } |
            ConvertTo-Json -Compress
    } else {
        Write-Host "KoBi LAN: $url"
        Write-Host "Setup 1-cham (quet QR hoac mo tren dien thoai): $setupUrl"
        Write-Host "Public trust profile: $profile"
        Write-Host "Public Windows certificate: $publicRoot"
        Write-Host "Trust display name: $($identity.name)"
        try {
            $pubWifi = @(Get-NetConnectionProfile -ErrorAction SilentlyContinue | Where-Object { $_.NetworkCategory -eq 'Public' })
            if ($pubWifi.Count -gt 0) {
                Write-Host "Luu y Firewall: Mang $($pubWifi[0].Name) dang o che do Public. Hay bam Allow neu Windows Firewall hoi quyen cho node.exe."
            }
        } catch { }
        if ($ShowKeys) {
            Write-Host "Watch key:  $($identity.watchKey)"
            Write-Host "Source key: $($identity.sourceKey)"
        } else {
            Write-Host 'Run with -PrepareOnly -ShowKeys locally to see the role keys.'
        }
    }
    if ($PrepareOnly) { exit 0 }

    $node = Join-Path $repo 'runtime\node.exe'
    if (-not [IO.File]::Exists($node)) {
        $node = (Get-Command node.exe -ErrorAction Stop).Source
    }
    $major = & $node -p "Number(process.versions.node.split('.')[0])"
    if ($LASTEXITCODE -ne 0 -or [int]$major -lt 22) { throw 'Node.js 22 or later is required.' }
    $env:BABY_LAN_HOST = $Ip
    $env:PORT = "$Port"
    $env:BABY_SOURCE_KEY = $identity.sourceKey
    $env:BABY_WATCH_KEY = $identity.watchKey
    $env:BABY_TLS_PFX_B64 = $leaf.pfx
    $env:BABY_TLS_PFX_PASSWORD = $leaf.password
    $env:BABY_SETUP_PROFILE = $profile
    $env:BABY_SETUP_CERT = $publicRoot
    $env:BABY_CERT_FP = $leafFingerprint
    $env:BABY_TRUST_NAME = $identity.name
    Remove-Item Env:BABY_TLS_KEY, Env:BABY_TLS_CERT -ErrorAction SilentlyContinue
    $nodeArgs = @((Join-Path $repo 'server.mjs'))
    if ($OpenViewer) { $nodeArgs += '--open-watch' }
    $stayAwakeOn = Enable-KoBiStayAwake (-not $AllowDisplaySleep)
    $env:KOBI_STAY_AWAKE = if ($stayAwakeOn) { '1' } else { '0' }
    if ($stayAwakeOn) {
        if ($AllowDisplaySleep) { Write-Host 'Giu he thong thuc (cho phep tat man hinh): Dang bat' }
        else { Write-Host 'Giu may thuc (chong Modern Standby): Dang bat' }
    }
    try {
        & $node @nodeArgs
        exit $LASTEXITCODE
    } finally {
        Disable-KoBiStayAwake
    }
} catch {
    if ($Json) { [ordered]@{ state = 'blocked'; reason = $_.Exception.Message } | ConvertTo-Json -Compress }
    else { [Console]::Error.WriteLine($_.Exception.Message) }
    exit 1
}
