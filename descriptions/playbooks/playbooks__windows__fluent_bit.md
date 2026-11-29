# Windows event forwarding with Fluent Bit

Select one Inventory host and set `windows_fluent_bit_enabled: true` in its
private variables. Set `windows_fluent_bit_receiver` to the TLS receiver
hostname and `windows_fluent_bit_ca_src` to the receiver CA bundle on the
controller. The default port is 6514. Override the list of collected event
channels in `windows_fluent_bit_channels` when required.

The play downloads the version and SHA-256 pinned Windows ZIP from Fluent Bit,
installs the native service and checks the configuration. Its default state is
stopped with startup disabled. Set `windows_fluent_bit_start: true` for the
pilot that should send events. The service checks the receiver certificate and
hostname, persists event bookmarks and keeps queued records on disk up to
`windows_fluent_bit_queue_limit`. Set the message size to match the receiver.

Before changing the live collector, verify event identity, timestamp, host,
severity and message on the receiver and the SIEM. The syslog message starts
with its Windows channel and event ID. Fluent Bit uses TCP/TLS connection
status for retrying and needs an end-to-end receipt test to verify ingestion.

<details>
<summary>Deutsch</summary>

# Windows-Ereignisse mit Fluent Bit weiterleiten

`windows_fluent_bit_enabled: true` für einen ausgewählten Host setzen.
`windows_fluent_bit_receiver` und `windows_fluent_bit_ca_src` geben den
TLS-Hostnamen und das CA-Bündel des Empfängers an. Der Standardport ist 6514.
`windows_fluent_bit_channels` bestimmt die gelesenen Ereigniskanäle.

Das Play prüft Version und SHA-256 des Herstellerpakets sowie die gerenderte
Konfiguration. Der Dienst startet mit `windows_fluent_bit_start: true`.
Fluent Bit speichert Leseposition und Warteschlange auf dem Host. Die
Obergrenzen für Warteschlange und Nachricht sind konfigurierbar. Die
Nachricht enthält Windows-Kanal und Ereignis-ID. Vor dem produktiven
Wechsel den Empfang und die Felder im Syslog und im SIEM prüfen.

</details>

- [Fluent Bit Windows service](https://docs.fluentbit.io/manual/installation/downloads/windows)
- [Fluent Bit syslog output](https://docs.fluentbit.io/manual/data-pipeline/outputs/syslog)
- [Fluent Bit buffers](https://docs.fluentbit.io/manual/administration/backpressure)
