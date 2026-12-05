function ConvertTo-JobConfigValue {
    param([AllowNull()]$Value)
    if ($Value -is [PSCustomObject]) {
        $map = @{}
        foreach ($property in $Value.PSObject.Properties) {
            $map[$property.Name] = ConvertTo-JobConfigValue $property.Value
        }
        return $map
    }
    if ($Value -is [array]) { return ,@($Value | ForEach-Object { ConvertTo-JobConfigValue $_ }) }
    return $Value
}

function Get-JobPrivateValues {
    param([AllowNull()]$Value)
    if ($Value -is [Collections.IDictionary]) {
        foreach ($key in $Value.Keys) {
            $child = $Value[$key]
            if ($key -match 'PASSWORD|PASSPHRASE|SECRET|TOKEN|API_KEY' -and $child -is [string] -and $child) {
                $child
            }
            elseif ($child -is [Collections.IDictionary] -or $child -is [array]) { Get-JobPrivateValues $child }
        }
    }
    elseif ($Value -is [array]) { foreach ($item in $Value) { Get-JobPrivateValues $item } }
}

function Get-JobConfig {
    param([Parameter(Mandatory)][string[]]$Path)
    $result = @{}
    foreach ($file in $Path) {
        Assert-JobPrivatePath -Path $file
        try {
            $data = [IO.File]::ReadAllText($file, [Text.Encoding]::UTF8) | ConvertFrom-Json -ErrorAction Stop
        }
        catch { throw 'Private job configuration could not be read.' }
        if ($data -isnot [PSCustomObject]) { throw 'A configuration object is required.' }
        foreach ($property in $data.PSObject.Properties) {
            $result[$property.Name] = ConvertTo-JobConfigValue $property.Value
        }
    }
    $script:PrivateValues = @(Get-JobPrivateValues $result)
    return $result
}
