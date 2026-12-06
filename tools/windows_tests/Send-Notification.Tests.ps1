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

        It 'retries Telegram starting at its first unacknowledged part' {
            $notification.text = ('a' * 1800) + ('b' * 1800) + 'c'
            $notification.legacy_body = $true
            $store = @{ Database = 'fixture' }
            Mock Invoke-JobSql {
                if ($Sql -like 'SELECT part*part=0*') { return @{ part = 0 } }
            }
            $result = Send-Notification -Channel telegram -Message $notification -Config $configuration -Store $store -ReportId 'fixture'
            $result.ok | Should -BeTrue
            Should -Invoke Invoke-RestMethod -Times 2 -Exactly
            Should -Invoke Invoke-RestMethod -Times 0 -Exactly -ParameterFilter {
                ([Text.Encoding]::UTF8.GetString($Body) | ConvertFrom-Json).text -eq ('a' * 1800)
            }
            Should -Invoke Invoke-JobSql -Times 2 -Exactly -ParameterFilter { $Sql -match 'INSERT OR REPLACE INTO notification_parts' }
        }

        It 'persists one outage, a six-hour reminder and a recovery' {
            $sqlite = Get-Command sqlite3 -CommandType Application -ErrorAction SilentlyContinue
            if (-not $sqlite) { Set-ItResult -Skipped -Because 'SQLite CLI is required'; return }
            $database = Join-Path $TestDrive 'jobs.sqlite3'
            $store = @{ Database = $database; Sqlite = $sqlite.Source }
            $schema = Join-Path (Split-Path (Split-Path $script:LibraryRoot -Parent) -Parent) 'lib/data/job-schema.sql'
            $null = Invoke-JobSql -Store $store -Sql ([IO.File]::ReadAllText($schema))
            $script:FixtureTime = 100000
            Mock Get-JobTimestamp { $script:FixtureTime }
            foreach ($offset in @(0,899,900,901,22499,22500)) {
                $script:FixtureTime = 100000 + $offset
                Save-NotificationOutcome -Store $store -Channel ntfy -Success $false -Recipients @('ntfy','mail')
                if ($offset -in @(900,22500)) {
                    @(Invoke-JobSql -Store $store -Sql 'SELECT channel FROM deliveries;').channel | Should -Be 'mail'
                    $null = Invoke-JobSql -Store $store -Sql 'DELETE FROM reports;'
                }
                else { @(Invoke-JobSql -Store $store -Sql 'SELECT * FROM reports;').Count | Should -Be 0 }
            }
            $script:FixtureTime++
            Save-NotificationOutcome -Store $store -Channel ntfy -Success $true -Recipients @('ntfy','mail')
            $script:FixtureTime++
            Save-NotificationOutcome -Store $store -Channel ntfy -Success $true -Recipients @('ntfy','mail')
            $result = @(Invoke-JobSql -Store $store -Sql 'SELECT body FROM reports;')
            $result.Count | Should -Be 1
            $result[0].body | Should -Match '^ntfy wieder'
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
