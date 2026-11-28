function ConvertTo-JobUserLogoff {
    param([Parameter(Mandatory)]$Event)

    if ($Event.Id -ne 4634) { return }
    $xml = New-Object System.Xml.XmlDocument
    $xml.XmlResolver = $null
    $xml.LoadXml($Event.ToXml())
    $fields = @{}
    foreach ($field in $xml.DocumentElement.EventData.Data) {
        $fields[$field.GetAttribute('Name')] = $field.InnerText
    }
    $sid = [string]$fields['TargetUserSid']
    $user = [string]$fields['TargetUserName']
    $domain = [string]$fields['TargetDomainName']
    if ($fields['LogonType'] -notin @('2','10','11','12') -or
        $sid -notmatch '^S-1-(5-21|12-1)(-[0-9]+){4}$' -or
        $user -notmatch '^[^\x00-\x1f\\]{1,128}$' -or $user.EndsWith('$')) { return }

    $account = if ($domain) { "$domain\$user" } else { $user }
    $time = $Event.TimeCreated.ToUniversalTime()
    return @{
        key = 'windows-logoff:{0}:{1}' -f [long]$Event.RecordId,$time.Ticks
        account = $account
        time = $time.ToString('u', [Globalization.CultureInfo]::InvariantCulture)
    }
}
