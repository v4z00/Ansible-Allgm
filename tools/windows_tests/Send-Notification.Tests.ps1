$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
Import-Module (Join-Path $root 'artifacts/script-library/windows/lib/ScriptLibrary.psm1') -Force

Describe 'Send-Notification' {
    InModuleScope ScriptLibrary {
        BeforeEach {
            $notification = @{ title = 'Fixture'; text = '<b>plain</b>'; severity = 'warning' }
            $configuration = @{
                notification_channels = @{
                    mail = @{ enabled = $true; to = 'ops@example.invalid'; smtp = @{} }
                    ntfy = @{ enabled = $true; server_url = 'https://ntfy.example.invalid'
                              topic = 'alerts'; token = 'tk_fixture'; priority_map = @{ warning = 5 } }
                    telegram = @{ enabled = $true; bot_token = '123:fixture'; chat_id = '-123' }
                }
            }
            Mock Send-NotificationMail {}
            Mock Invoke-RestMethod { @{ ok = $true } }
        }

        It 'uses the existing mail adapter and rejects injected subjects' {
            (Send-Notification -Channel mail -Message $notification -Config $configuration).ok | Should -BeTrue
            $notification.title = "Fixture`r`nBcc: injected"
            (Send-Notification -Channel mail -Message $notification -Config $configuration).ok | Should -BeFalse
            Should -Invoke Send-NotificationMail -Times 1 -Exactly
        }

        It 'sets the ntfy bearer, title, tags and override priority' {
            (Send-Notification -Channel ntfy -Message $notification -Config $configuration).ok | Should -BeTrue
            Should -Invoke Invoke-RestMethod -Times 1 -Exactly -ParameterFilter {
                [string]$Uri -eq 'https://ntfy.example.invalid/alerts' -and
                    $Headers.Authorization -ceq 'Bearer tk_fixture' -and $Headers.Title -ceq 'Fixture' -and
                    $Headers.Priority -ceq '5' -and $Headers.Tags -ceq 'warning'
            }
        }

        It 'sends Telegram without enabling formatting and hides transport errors' {
            (Send-Notification -Channel telegram -Message $notification -Config $configuration).ok | Should -BeTrue
            Should -Invoke Invoke-RestMethod -Times 1 -Exactly -ParameterFilter {
                ([Text.Encoding]::UTF8.GetString($Body) | ConvertFrom-Json).text -match '<b>plain</b>'
            }
            Mock Invoke-RestMethod { throw '123:fixture' }
            $result = Send-Notification -Channel telegram -Message $notification -Config $configuration
            $result.ok | Should -BeFalse
            ($result | ConvertTo-Json) | Should -Not -Match '123:fixture'
        }

        It 'rejects unauthenticated ntfy and unapproved http without contacting a service' {
            $configuration.notification_channels.ntfy.token = ''
            (Send-Notification -Channel ntfy -Message $notification -Config $configuration).ok | Should -BeFalse
            $configuration.notification_channels.ntfy.token = 'tk_fixture'
            $configuration.notification_channels.ntfy.server_url = 'http://ntfy.example.invalid'
            (Send-Notification -Channel ntfy -Message $notification -Config $configuration).ok | Should -BeFalse
            Should -Invoke Invoke-RestMethod -Times 0 -Exactly
        }
    }
}
