function Get-JobUserLogoffEvents {
    param([Parameter(Mandatory)][datetime]$From, [Parameter(Mandatory)][datetime]$Until)

    $min = $From.ToString('o', [Globalization.CultureInfo]::InvariantCulture)
    $max = $Until.ToString('o', [Globalization.CultureInfo]::InvariantCulture)
    $query = "*[System[Provider[@Name='Microsoft-Windows-Security-Auditing'] and EventID=4634 and TimeCreated[@SystemTime >= '$min' and @SystemTime < '$max']]] and *[EventData[Data[@Name='LogonType']='2' or Data[@Name='LogonType']='10' or Data[@Name='LogonType']='11' or Data[@Name='LogonType']='12']]"
    try { Get-WinEvent -LogName Security -FilterXPath $query -Oldest -ErrorAction Stop }
    catch {
        if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound,*') { throw }
    }
}
