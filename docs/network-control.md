# Development HTTPS control (M2A slice 3)

Station only, no default credentials or unauthenticated control. NVS namespace labkvm requires string entries ssid, pass (WPA2 PSK 8..63 chars), token (64 lowercase hex), cert and key (PEM). Missing/invalid NVS leaves USB in neutral development mode; never erase NVS automatically. No network provisioning or hardware flashing is performed by CI. The development standalone partition table is **not** a launcher layout. Before any flash, verify board/recovery and NVS offsets, and keep all provisioning artifacts private. Use [local provisioning](provisioning.md) to create the private NVS image; do not put credentials in the repository or GitHub Actions.

HTTPS uses provisioned self-signed certificate with SAN matching the device IP/DNS name. Host uses only the explicit trust file; no plaintext fallback, redirect, or mutation retry. Authenticated operators choose the target by known USB serial, current boot ID and explicit arm action. The boot ID plus monotonically increasing lease ID and sequence reject stale inputs. A key response 202 means queued, not physically delivered. Query status until the matching last_seq is transport-complete; timeout/uncertain result must stop the experiment. No automatic replay. Wi-Fi disconnect and USB disconnect/protocol changes revoke arming. Station association is retried in the same boot at most once per 5 seconds (initial attempt on start); timer ticks are queued onto the default event loop, with no storage or API replay. Association success stops retries; DHCP recovery remains with ESP-IDF. Physical AP outage/recovery remains unverified. Remote HID is blocked during writable export, including synchronous SD/MSC work; the nominal key deadlines are not independent of owner-task I/O. Network socket loss cannot guarantee immediate disarm; the tap deadline and lease bound exposure.

## CLI development usage (after verified provisioning)

```bash
PYTHONPATH=host python3 -m lab_kvm control --url https://DEVICE --ca device.pem --token-file token.txt status
# use exact values observed in status, only after operator selects the physical target:
PYTHONPATH=host python3 -m lab_kvm control --url https://DEVICE --ca device.pem --token-file token.txt arm --serial SERIAL --boot-id BOOT_ID --lease-ms 10000
PYTHONPATH=host python3 -m lab_kvm control --url https://DEVICE --ca device.pem --token-file token.txt key --boot-id BOOT_ID --lease-id LEASE_ID --seq 1 --usage 0x3b
PYTHONPATH=host python3 -m lab_kvm control --url https://DEVICE --ca device.pem --token-file token.txt disarm
```

0x3b is F2 (raw HID usage). The CLI deliberately does not choose an EFI mapping, enter text automatically or retry. A physical-local arm switch, secure NVS/flash encryption and certificate rotation are not implemented. Do not expose the device beyond the trusted local network. TLS certificate/private key and token in NVS are sensitive; do not upload flash backups. A separate real local TLS integration test verifies the host client against a Python test server; the ESP32 TLS server and Wi-Fi/HID target remain untested physically.
