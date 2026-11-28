function Read-GpoRegistryPolicy {
    # Read registry.pol for comparison only. Updates use GroupPolicy cmdlets.
    param([Parameter(Mandatory)][byte[]]$Bytes,[string[]]$StringNames = @())
    if ($Bytes.Length -gt 8MB) { throw 'Registry policy exceeds the supported size.' }
    $stream = New-Object IO.MemoryStream(,$Bytes)
    $reader = New-Object IO.BinaryReader($stream)
    $values = @{}
    try {
        if ($reader.ReadUInt32() -ne 0x67655250 -or $reader.ReadUInt32() -ne 1) { throw 'Invalid registry policy header.' }
        while ($stream.Position -lt $stream.Length) {
            if ($reader.ReadUInt16() -ne 91) { throw 'Invalid registry policy entry.' }
            $key = Read-GpoPolicyString -Reader $reader
            if ($reader.ReadUInt16() -ne 59) { throw 'Invalid registry policy separator.' }
            $name = Read-GpoPolicyString -Reader $reader
            if ($reader.ReadUInt16() -ne 59) { throw 'Invalid registry policy separator.' }
            $type = $reader.ReadUInt32()
            if ($reader.ReadUInt16() -ne 59) { throw 'Invalid registry policy separator.' }
            $size = $reader.ReadUInt32()
            if ($reader.ReadUInt16() -ne 59 -or $size -gt $stream.Length - $stream.Position - 2) { throw 'Invalid registry policy value size.' }
            $data = $reader.ReadBytes($size)
            if ($reader.ReadUInt16() -ne 93) { throw 'Invalid registry policy terminator.' }
            $identity = ('HKLM\' + $key + '\' + $name).ToLowerInvariant()
            if ($type -eq 4 -and $size -eq 4 -and -not $name.StartsWith('**')) {
                $values[$identity] = [BitConverter]::ToUInt32($data,0)
            }
            # Compare only this known policy string; do not decode unrelated registry strings.
            if ($type -eq 1 -and $size -in @(20,26) -and $identity -eq 'hklm\software\policies\microsoft\windows\powershell\executionpolicy') {
                $mode = [Text.Encoding]::Unicode.GetString($data).TrimEnd([char]0)
                if ($mode -cin @('AllSigned','RemoteSigned')) { $values[$identity] = $mode }
            }
            elseif ($type -eq 1 -and $size -le 8194 -and ($size % 2 -eq 0) -and $identity -in $StringNames) {
                $values[$identity] = [Text.Encoding]::Unicode.GetString($data).TrimEnd([char]0)
            }
        }
    }
    finally { $reader.Dispose(); $stream.Dispose() }
    return $values
}
