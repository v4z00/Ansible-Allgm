function Save-NotificationOutcome {
    param(
        [hashtable]$Store,
        [string]$Channel,
        [bool]$Success,
        [string[]]$Recipients,
        [ValidateRange(1,86400)][int]$Threshold = 900
    )
    $peers = @($Recipients | Where-Object { $_ -cne $Channel } | Select-Object -Unique)
    $recipientSql = ($peers | ForEach-Object { 'SELECT ' + (ConvertTo-JobSqlLiteral $_) + ' AS channel' }) -join ' UNION ALL '
    $now = ConvertTo-JobSqlLiteral (Get-JobTimestamp)
    $name = ConvertTo-JobSqlLiteral $Channel
    $id = ConvertTo-JobSqlLiteral ([Guid]::NewGuid().ToString())
    $state = if ($Success) { 1 } else { 0 }
    $title = if ($Success) { "$Channel wieder verfuegbar / restored" } else { "$Channel gestoert seit / unavailable since" }
    $message = ConvertTo-JobSqlLiteral ($title + ' ')
    $enqueue = ''
    if ($peers.Count) {
        $enqueue = @"
INSERT INTO reports(id,category,created,body)
SELECT $id,'notification-health',$now,$message || strftime('%Y-%m-%dT%H:%M:%SZ',failed_since,'unixepoch')
FROM notification_health WHERE channel=$name AND checked_at<=$now
AND (($state=1 AND last_notice IS NOT NULL)
     OR ($state=0 AND $now-failed_since>=$Threshold AND (last_notice IS NULL OR $now-last_notice>=21600)
         AND NOT EXISTS(SELECT 1 FROM reports WHERE category='notification-health'
                        AND substr(body,1,length($message))=$message)));
INSERT INTO deliveries(report_id,channel,status,updated)
SELECT $id,peer.channel,'pending',$now FROM ($recipientSql) peer WHERE EXISTS(SELECT 1 FROM reports WHERE id=$id);
"@
    }
    $null = Invoke-JobSql -Store $Store -Sql @"
BEGIN IMMEDIATE;
$enqueue
DELETE FROM notification_health WHERE channel=$name AND $state=1 AND checked_at<=$now;
INSERT INTO notification_health(channel,failed_since,last_notice,checked_at)
SELECT $name,$now,NULL,$now WHERE $state=0
ON CONFLICT(channel) DO UPDATE SET checked_at=excluded.checked_at,
last_notice=CASE WHEN EXISTS(SELECT 1 FROM reports WHERE id=$id) THEN $now ELSE notification_health.last_notice END
WHERE notification_health.checked_at<=$now;
COMMIT;
"@
}
