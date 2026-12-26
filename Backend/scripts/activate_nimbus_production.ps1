param(
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'

$backendDirectory = Split-Path -Parent $PSScriptRoot
$managePy = Join-Path $backendDirectory 'manage.py'
$python = Join-Path $backendDirectory '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $managePy -PathType Leaf)) {
    throw 'Backend manage.py was not found; stopped.'
}
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Backend virtual-environment Python was not found; stopped.'
}

$processVariableNames = @(
    'DATABASE_URL',
    'DJANGO_SECRET_KEY',
    'DEBUG',
    'EMAIL_BACKEND',
    'BREVO_API_KEY',
    'DEFAULT_FROM_EMAIL',
    'NIMBUS_EXPECTED_NEON_HOST',
    'NIMBUS_EXPECTED_NEON_DATABASE',
    'NIMBUS_SKIP_DOTENV'
)
$previousValues = @{}
foreach ($name in $processVariableNames) {
    $previousValues[$name] =
        [Environment]::GetEnvironmentVariable($name, 'Process')
}

function Set-SecretProcessVariable {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Prompt
    )

    $secureValue = Read-Host -Prompt $Prompt -AsSecureString
    $bstr = [IntPtr]::Zero
    try {
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR(
            $secureValue
        )
        $value = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
        [Environment]::SetEnvironmentVariable($Name, $value, 'Process')
    }
    finally {
        if ($bstr -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        }
        $secureValue.Dispose()
        Remove-Variable value -ErrorAction SilentlyContinue
    }
}

try {
    $env:NIMBUS_SKIP_DOTENV = '1'
    Set-SecretProcessVariable 'DATABASE_URL' 'Paste production Neon DATABASE_URL'
    Set-SecretProcessVariable 'DJANGO_SECRET_KEY' 'Enter production DJANGO_SECRET_KEY'
    Set-SecretProcessVariable 'BREVO_API_KEY' 'Enter production BREVO_API_KEY'

    [Environment]::SetEnvironmentVariable('DEBUG', 'False', 'Process')
    [Environment]::SetEnvironmentVariable(
        'EMAIL_BACKEND',
        'anymail.backends.brevo.EmailBackend',
        'Process'
    )
    [Environment]::SetEnvironmentVariable(
        'DEFAULT_FROM_EMAIL',
        (Read-Host 'Enter production DEFAULT_FROM_EMAIL'),
        'Process'
    )
    [Environment]::SetEnvironmentVariable(
        'NIMBUS_EXPECTED_NEON_HOST',
        (Read-Host 'Enter exact expected Neon hostname'),
        'Process'
    )
    [Environment]::SetEnvironmentVariable(
        'NIMBUS_EXPECTED_NEON_DATABASE',
        (Read-Host 'Enter exact expected Neon database name'),
        'Process'
    )

    foreach ($name in $processVariableNames) {
        if ([string]::IsNullOrWhiteSpace(
            [Environment]::GetEnvironmentVariable($name, 'Process')
        )) {
            throw 'A required production setting is missing or blank; stopped.'
        }
    }

    $databaseUrl = [Environment]::GetEnvironmentVariable(
        'DATABASE_URL',
        'Process'
    )
    try {
        $databaseUri = [System.Uri]::new(
            $databaseUrl,
            [System.UriKind]::Absolute
        )
    }
    catch {
        throw 'DATABASE_URL is not a valid absolute connection URL; stopped.'
    }

    if (@('postgresql', 'postgres') -notcontains
        $databaseUri.Scheme.ToLowerInvariant()) {
        throw 'DATABASE_URL is not a PostgreSQL URL; stopped.'
    }
    if ([string]::IsNullOrWhiteSpace($databaseUri.UserInfo)) {
        throw 'DATABASE_URL has no database credentials; stopped.'
    }

    $actualHost = $databaseUri.DnsSafeHost.TrimEnd('.').ToLowerInvariant()
    $expectedHost = [Environment]::GetEnvironmentVariable(
        'NIMBUS_EXPECTED_NEON_HOST',
        'Process'
    ).Trim().TrimEnd('.').ToLowerInvariant()
    if (-not $actualHost.EndsWith(
            '.neon.tech',
            [StringComparison]::Ordinal
        ) -or $actualHost -cne $expectedHost) {
        throw 'DATABASE_URL host is not the exact expected Neon host; stopped before Django started.'
    }

    $actualDatabase = [System.Uri]::UnescapeDataString(
        $databaseUri.AbsolutePath.TrimStart('/')
    )
    $expectedDatabase = [Environment]::GetEnvironmentVariable(
        'NIMBUS_EXPECTED_NEON_DATABASE',
        'Process'
    ).Trim()
    if ([string]::IsNullOrWhiteSpace($actualDatabase) -or
        $actualDatabase -cne $expectedDatabase) {
        throw 'DATABASE_URL database does not match the expected database; stopped before Django started.'
    }

    $sslModeParameters = @()
    foreach ($pair in $databaseUri.Query.TrimStart('?').Split('&')) {
        if ([string]::IsNullOrEmpty($pair)) {
            continue
        }

        $parts = $pair.Split('=', 2)
        $parameterName = [System.Uri]::UnescapeDataString(
            $parts[0].Replace('+', ' ')
        )
        if ($parameterName -ieq 'sslmode') {
            if ($parts.Count -ne 2) {
                throw 'DATABASE_URL has a malformed sslmode parameter; stopped before Django started.'
            }
            $sslModeParameters += [pscustomobject]@{
                Name = $parameterName
                Value = [System.Uri]::UnescapeDataString(
                    $parts[1].Replace('+', ' ')
                )
            }
        }
    }

    if ($sslModeParameters.Count -ne 1 -or
        $sslModeParameters[0].Name -cne 'sslmode') {
        throw 'DATABASE_URL must contain exactly one lowercase sslmode parameter; stopped before Django started.'
    }
    $sslMode = $sslModeParameters[0].Value.Trim().ToLowerInvariant()
    if (@('require', 'verify-ca', 'verify-full') -notcontains $sslMode) {
        throw 'DATABASE_URL must require TLS with sslmode=require, verify-ca, or verify-full; stopped before Django started.'
    }

    try {
        $senderAddress = [System.Net.Mail.MailAddress]::new(
            [Environment]::GetEnvironmentVariable(
                'DEFAULT_FROM_EMAIL',
                'Process'
            )
        ).Address
    }
    catch {
        throw 'DEFAULT_FROM_EMAIL is invalid; stopped before Django started.'
    }
    $senderDomain = $senderAddress.Substring(
        $senderAddress.LastIndexOf('@') + 1
    )
    if ($senderDomain -ieq 'localhost' -or
        $senderDomain.ToLowerInvariant().EndsWith('.localhost')) {
        throw 'DEFAULT_FROM_EMAIL must use a non-local domain; stopped before Django started.'
    }

    if ($Apply) {
        $commandOutput = & $python $managePy activate_nimbus_production 2>&1
    }
    else {
        $commandOutput = & $python $managePy activate_nimbus_production --plan-only 2>&1
    }
    $commandExitCode = $LASTEXITCODE
    $outputText = ($commandOutput | ForEach-Object {
        $_.ToString()
    }) -join [Environment]::NewLine

    $userInfoParts = @()
    if (-not [string]::IsNullOrEmpty($databaseUri.UserInfo)) {
        $userInfoParts = $databaseUri.UserInfo.Split(':', 2)
    }
    $encodedUsername = ''
    $encodedPassword = ''
    if ($userInfoParts.Count -gt 0) {
        $encodedUsername = $userInfoParts[0]
    }
    if ($userInfoParts.Count -gt 1) {
        $encodedPassword = $userInfoParts[1]
    }
    $username = [System.Uri]::UnescapeDataString($encodedUsername)
    $password = [System.Uri]::UnescapeDataString($encodedPassword)

    $sensitiveValues = @(
        [Environment]::GetEnvironmentVariable('DATABASE_URL', 'Process'),
        [Environment]::GetEnvironmentVariable('DJANGO_SECRET_KEY', 'Process'),
        [Environment]::GetEnvironmentVariable('BREVO_API_KEY', 'Process'),
        $databaseUri.UserInfo,
        [System.Uri]::UnescapeDataString($databaseUri.UserInfo),
        $encodedUsername,
        $username,
        $encodedPassword,
        $password
    )
    foreach ($candidate in $sensitiveValues) {
        if (-not [string]::IsNullOrEmpty($candidate) -and
            $outputText.IndexOf(
                $candidate,
                [StringComparison]::Ordinal
            ) -ge 0) {
            throw 'Command output was suppressed because it matched a sensitive-value pattern.'
        }
    }
    if ([regex]::IsMatch($outputText, '(?i)postgres(?:ql)?://\S+')) {
        throw 'Command output was suppressed because it matched a connection-URL pattern.'
    }

    if (-not [string]::IsNullOrWhiteSpace($outputText)) {
        Write-Output $outputText
    }
    if ($commandExitCode -ne 0) {
        if ($Apply) {
            throw "APPLY command failed with exit code $commandExitCode; inspect production state before any rerun."
        }
        throw "PLAN-only command failed with exit code $commandExitCode; no APPLY command was run."
    }
}
finally {
    foreach ($name in $processVariableNames) {
        [Environment]::SetEnvironmentVariable(
            $name,
            $previousValues[$name],
            'Process'
        )
    }

    Remove-Variable databaseUrl, databaseUri, actualHost, expectedHost,
        actualDatabase, expectedDatabase, sslModeParameters, sslMode,
        senderAddress, senderDomain, commandOutput, commandExitCode,
        outputText, userInfoParts, encodedUsername, username,
        encodedPassword, password, sensitiveValues, candidate, previousValues,
        processVariableNames, managePy, python, backendDirectory `
        -ErrorAction SilentlyContinue
}
