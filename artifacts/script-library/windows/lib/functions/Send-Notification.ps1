function Invoke-NotificationRetry {
    param([scriptblock]$Operation)
    for ($attempt = 0; $attempt -lt 3; $attempt++) {
        try { return & $Operation }
        catch {
            $exception = $_.Exception
            $transient = $exception -is [TimeoutException]
            if ($exception -is [Net.Mail.SmtpException]) {
                $code = [int]$exception.StatusCode
                $transient = $code -ge 400 -and $code -lt 500
            }
            if ($exception.PSObject.Properties['Response'] -and $exception.Response) {
                $code = [int]$exception.Response.StatusCode
                $transient = $code -eq 429 -or $code -ge 500
            }
            if (-not $transient -or $attempt -eq 2) { throw 'Notification transport failed.' }
            $delay = [math]::Pow(2, $attempt)
            if ($exception.PSObject.Properties['Response'] -and $exception.Response -and
                [int]$exception.Response.StatusCode -eq 429) {
                try { $header = [string](@($exception.Response.Headers.GetValues('Retry-After'))[0]) }
                catch { $header = '' }
                [long]$seconds = 0
                $date = [DateTimeOffset]::MinValue
                if ([long]::TryParse($header, [ref]$seconds)) { $delay = $seconds }
                elseif ([DateTimeOffset]::TryParse($header, [Globalization.CultureInfo]::InvariantCulture,
                    [Globalization.DateTimeStyles]::AllowWhiteSpaces, [ref]$date)) {
                    $delay = [Math]::Ceiling(($date - [DateTimeOffset]::UtcNow).TotalSeconds)
                }
            }
            Start-Sleep -Seconds ([int][Math]::Max(0, [Math]::Min(30, $delay)))
        }
    }
}

function Invoke-NotificationHttp {
    param([hashtable]$Request, [bool]$Validate)
    $original = [Net.ServicePointManager]::ServerCertificateValidationCallback
    try {
        # PowerShell 5.1 has no per-request switch. Restore the legacy process setting after this call.
        if (-not $Validate) {
            if ($PSVersionTable.PSVersion.Major -ge 6) { $Request.SkipCertificateCheck = $true }
            else {
                if (-not ('V4NotificationCertificatePolicy' -as [type])) {
                    Add-Type -TypeDefinition @'
using System.Net.Security;
public static class V4NotificationCertificatePolicy {
    public static readonly RemoteCertificateValidationCallback Allow = (sender, cert, chain, errors) => true;
}
'@
                }
                [Net.ServicePointManager]::ServerCertificateValidationCallback = [V4NotificationCertificatePolicy]::Allow
            }
        }
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        return Invoke-NotificationRetry { Invoke-RestMethod @Request -MaximumRedirection 0 -TimeoutSec 30 -ErrorAction Stop }
    }
    finally { [Net.ServicePointManager]::ServerCertificateValidationCallback = $original }
}

function Send-NotificationMail {
    param([string]$Title, [string]$Body, [hashtable]$Settings)
    $smtp = $Settings['smtp']
    $recipient = $Settings['to']
    foreach ($value in @($smtp['host'], $smtp['sender'], $recipient)) {
        if (-not $value -or [string]$value -match '[\x00-\x1F\x7F]') { throw 'SMTP configuration incomplete.' }
    }
    $mode = if ($smtp['tls']) { $smtp['tls'] } else { 'starttls' }
    $auth = if ($smtp['auth']) { $smtp['auth'] } else { 'none' }
    if ($mode -cnotin @('none','starttls') -or $auth -cnotin @('none','password')) { throw 'Invalid SMTP mode.' }
    $port = if ($smtp['port']) { [int]$smtp['port'] } elseif ($mode -eq 'none') { 25 } else { 587 }
    if ($port -lt 1 -or $port -gt 65535) { throw 'Invalid SMTP port.' }
    $client = New-Object Net.Mail.SmtpClient([string]$smtp['host'], $port)
    try {
        $client.UseDefaultCredentials = $false
        $client.EnableSsl = $mode -eq 'starttls'
        $client.Timeout = 30000
        if ($auth -eq 'password') {
            if (-not $smtp['username'] -or -not $smtp['password']) { throw 'SMTP credentials incomplete.' }
            $client.Credentials = New-Object Net.NetworkCredential([string]$smtp['username'], [string]$smtp['password'])
        }
        $mail = New-Object Net.Mail.MailMessage([string]$smtp['sender'], [string]$recipient)
        try {
            $mail.Subject = ConvertTo-JobAsciiMail $Title
            $mail.Body = ConvertTo-JobAsciiMail $Body
            $mail.SubjectEncoding = [Text.Encoding]::ASCII
            $mail.BodyEncoding = [Text.Encoding]::ASCII
            Invoke-NotificationRetry { $client.Send($mail) }
        }
        finally { $mail.Dispose() }
    }
    finally { $client.Dispose() }
}

function Limit-NotificationText {
    param([string]$Text, [int]$Bytes)
    $encoding = [Text.Encoding]::UTF8
    if ($encoding.GetByteCount($Text) -le $Bytes) { return $Text }
    $suffix = "`n[gek$([char]0x00fc)rzt / truncated]"
    $limit = $Bytes - $encoding.GetByteCount($suffix)
    $length = [Math]::Min($Text.Length, $limit)
    while ($encoding.GetByteCount($Text.Substring(0, $length)) -gt $limit) { $length-- }
    if ($length -gt 0 -and [char]::IsHighSurrogate($Text[$length - 1])) { $length-- }
    return $Text.Substring(0, $length) + $suffix
}

function Send-Notification {
    param(
        [Parameter(Mandatory)][string]$Channel,
        [Parameter(Mandatory)][hashtable]$Message,
        [Parameter(Mandatory)][hashtable]$Config,
        [hashtable]$Store,
        [string]$ReportId
    )
    $result = @{ channel = $null; ok = $false; code = 'invalid_configuration' }
    try {
        if (-not (Get-NotificationRegistry).channels.ContainsKey($Channel) -or $Channel -cne $Channel.ToLowerInvariant()) {
            return $result
        }
        $result.channel = $Channel
        $settings = Get-NotificationSettings -Channel $Channel -Config $Config
        if (-not $settings -or $settings['enabled'] -ne $true) { return $result }
        $severity = if ($Message['severity']) { $Message['severity'] } else { 'info' }
        $priorities = @{ info = 3; warning = 4; critical = 5 }
        if (-not $priorities.ContainsKey($severity) -or [string]$Message['title'] -match '[\x00-\x1f\x7f]') { return $result }
        $secrets = @(Get-JobPrivateValues $Config)
        $title = ConvertTo-JobSafeText $Message['title'] -Limit 240 -Secrets $secrets
        $body = ConvertTo-JobSafeText $Message['text'] -Limit ([int]::MaxValue) -Secrets $secrets
        if (-not $Message['legacy_body']) {
            $metadata = @($Message['source'], $Message['timestamp']) | Where-Object { $_ }
            $body = (@($title, ($metadata -join ' / '), $body, $Message['link']) | Where-Object { $_ }) -join "`n"
            $body = ConvertTo-JobSafeText $body -Limit ([int]::MaxValue) -Secrets $secrets
        }
        $tls = if ($Config['tls_validate_certs']) { $Config['tls_validate_certs'] } else { @{} }
        switch ($Channel) {
            mail { Send-NotificationMail -Title $title -Body (Limit-NotificationText $body 65536) -Settings $settings }
            ntfy {
                $url = $null
                if (-not [uri]::TryCreate($settings['server_url'], [UriKind]::Absolute, [ref]$url) -or
                    -not $url.Host -or $url.UserInfo -or $url.Query -or $url.Fragment -or
                    ($url.Scheme -ne 'https' -and ($url.Scheme -ne 'http' -or $settings['allow_http'] -ne $true)) -or
                    $settings['topic'] -cnotmatch '^[A-Za-z0-9_-]{1,64}$') { return $result }
                if (($settings['token'] -and $settings['token'] -cnotmatch '^tk_[A-Za-z0-9_-]+$') -or
                    (-not $settings['token'] -and $settings['allow_anonymous'] -ne $true)) { return $result }
                $priority = if ($settings['priority_map'] -and $settings['priority_map'].ContainsKey($severity)) {
                    $settings['priority_map'][$severity]
                } else { $priorities[$severity] }
                if ($priority -notin 1..5) { return $result }
                if ($title -match '[^\x20-\x7e]|=\?') {
                    $title = '=?UTF-8?B?' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($title)) + '?='
                }
                $headers = @{ Title = $title; Priority = [string]$priority; Tags = $severity }
                if ($settings['token']) { $headers.Authorization = 'Bearer ' + $settings['token'] }
                $request = @{
                    Method = 'Post'; Uri = $url.AbsoluteUri.TrimEnd('/') + '/' + $settings['topic']
                    Body = [Text.Encoding]::UTF8.GetBytes((Limit-NotificationText $body 4096))
                    Headers = $headers; ContentType = 'text/plain; charset=utf-8'
                }
                $null = Invoke-NotificationHttp -Request $request -Validate ($tls['ntfy_notification'] -ne $false)
            }
            telegram {
                if ($settings['bot_token'] -cnotmatch '^[0-9]+:[A-Za-z0-9_-]+$' -or
                    -not $settings['chat_id'] -or [string]$settings['chat_id'] -match '\s') { return $result }
                $body = Limit-NotificationText $body 65536
                $part = -1
                $hash = [Security.Cryptography.SHA256]::Create()
                try {
                    for ($offset = 0; $offset -lt $body.Length; $offset += $length) {
                        $part++

                        $length = [Math]::Min(1800, $body.Length - $offset)
                        if ([char]::IsHighSurrogate($body[$offset + $length - 1])) { $length-- }
                        $text = $body.Substring($offset, $length)
                        if ($Store -and $ReportId) {
                            $report = ConvertTo-JobSqlLiteral $ReportId
                            $digest = ConvertTo-JobSqlLiteral ([BitConverter]::ToString(
                                $hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($text))).Replace('-', '').ToLowerInvariant())
                            $done = @(Invoke-JobSql -Store $Store -Sql "SELECT part FROM notification_parts WHERE report_id=$report AND channel='telegram' AND part=$part AND digest=$digest;")
                            if ($done.Count) { continue }
                        }
                        $data = @{ chat_id = $settings['chat_id']; text = $text }
                        $request = @{
                            Method = 'Post'; Uri = 'https://api.telegram.org/bot' + $settings['bot_token'] + '/sendMessage'
                            Body = [Text.Encoding]::UTF8.GetBytes(($data | ConvertTo-Json -Compress))
                            ContentType = 'application/json; charset=utf-8'
                        }
                        $answer = Invoke-NotificationHttp -Request $request -Validate (
                            $tls['telegram_notification'] -ne $false -and $Config['TELEGRAM_VALIDATE_CERTS'] -ne $false)
                        if ($answer.ok -ne $true) { throw 'Notification rejected.' }
                        if ($Store -and $ReportId) {
                            $now = ConvertTo-JobSqlLiteral (Get-JobTimestamp)
                            $null = Invoke-JobSql -Store $Store -Sql @"
BEGIN IMMEDIATE;
INSERT OR REPLACE INTO notification_parts VALUES($report,'telegram',$part,$digest);
UPDATE deliveries SET lease_until=$now+300,updated=$now WHERE report_id=$report AND channel='telegram' AND status='sending';
COMMIT;
"@
                        }
                    }
                }
                finally { $hash.Dispose() }
            }
        }
        $result.ok = $true
        $result.code = 'sent'
    }
    catch { $result.code = 'delivery_failed' }
    return $result
}
