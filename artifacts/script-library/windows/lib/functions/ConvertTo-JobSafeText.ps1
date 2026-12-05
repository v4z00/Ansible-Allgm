function ConvertTo-JobSafeText {
    param([AllowNull()][string]$Text, [int]$Limit = 1000, [string[]]$Secrets = @())
    if ($null -eq $Text) { return '' }
    $value = $Text
    foreach ($secret in (@($script:PrivateValues) + $Secrets | Select-Object -Unique | Sort-Object -Property Length -Descending)) { if ($secret) { $value = $value.Replace($secret, '[redacted]') } }
    $value = [regex]::Replace($value, '(?i)(?:https?://)?api\.telegram\.org/bot[^/\s]+', '[telegram]')
    $value = [regex]::Replace($value, '(?i)(password|passwd|secret|token|authorization|api[_-]?key)\s*[:=]\s*[^\s,;]+', '$1=[redacted]')
    $value = [regex]::Replace($value, '([a-z][a-z0-9+.-]*://)[^\s/@]+:[^\s/@]+@', '$1[redacted]@')
    $value = [regex]::Replace($value, '\btk_[A-Za-z0-9_-]+\b', '[redacted]')
    $value = [regex]::Replace($value, '[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F\p{Cf}]', '')
    return $value.Substring(0, [Math]::Min($value.Length, $Limit))
}
