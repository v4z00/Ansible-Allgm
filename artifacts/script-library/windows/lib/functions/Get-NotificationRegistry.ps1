function Get-NotificationRegistry {
    $path = Join-Path $script:LibraryRoot 'data/notification-channels.tsv'
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        $path = Join-Path (Split-Path (Split-Path $script:LibraryRoot -Parent) -Parent) 'lib/data/notification-channels.tsv'
    }
    $registry = @{ channels = @{}; routes = @{} }
    foreach ($line in [IO.File]::ReadAllLines($path, [Text.Encoding]::ASCII)) {
        $kind, $name, $value = $line.Split([char]9)
        if ($kind -eq 'channel') { $registry.channels[$name] = $value -ceq 'true' }
        elseif ($kind -eq 'route') { $registry.routes[$name] = @($value) }
    }
    return $registry
}
