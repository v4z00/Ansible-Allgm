function Get-NotificationSettings {
    param([string]$Channel, [hashtable]$Config)
    if ($Config.ContainsKey('notification_channels')) {
        return $Config['notification_channels'][$Channel]
    }
    switch ($Channel) {
        mail {
            $to = if ($Config['EMAIL']) { $Config['EMAIL'] } else { $Config['MAIL_TO'] }
            return @{
                enabled = [bool]$to; to = $to
                smtp = @{
                    host = $Config['SMTP_HOST']; port = $Config['SMTP_PORT']; tls = $Config['SMTP_TLS']
                    auth = $Config['SMTP_AUTH']; sender = $Config['SMTP_FROM']
                    username = $Config['SMTP_USERNAME']; password = $Config['SMTP_PASSWORD']
                }
            }
        }
        telegram {
            $token = if ($Config['BOT_TOKEN']) { $Config['BOT_TOKEN'] } else { $Config['TELEGRAM_BOT_TOKEN'] }
            $chat = if ($Config['CHAT_ID']) { $Config['CHAT_ID'] } else { $Config['TELEGRAM_CHAT_ID'] }
            return @{ enabled = [bool]($token -or $chat); bot_token = $token; chat_id = $chat }
        }
        default { return @{ enabled = $false } }
    }
}
