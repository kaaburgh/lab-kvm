# Local development provisioning (no flash)

Use a local Python 3.11+ environment with the ESP-IDF v5.5.2 NVS generator installed, and OpenSSL. The endpoint must have a stable address/DNS name that matches the generated certificate; reserve a DHCP address in the router if necessary. No mDNS is implemented yet.

From a source checkout (run in an ESP-IDF environment, not CI):

```bash
mkdir -p "$HOME/.config/labkvm"
PYTHONPATH=host python3 -m lab_kvm provision \
  --identity 192.0.2.10 \
  --output-dir "$HOME/.config/labkvm/test-device" \
  --nvs-generator "$IDF_PATH/components/nvs_flash/nvs_partition_generator/nvs_partition_gen.py"
```

Replace the documentation address 192.0.2.10 with the actual reserved address or DNS name. Enter SSID and password interactively; the password is hidden. Output directory must be new and outside the checkout. The command creates device.pem (self-signed certificate used as explicit trust anchor), token.txt (random 256-bit bearer), and nvs.bin (0x6000-byte secret-bearing NVS image). The temporary private key and CSV are removed; the key remains in nvs.bin. Keep the directory private. No automatic upload or flash. The development NVS offset is 0x9000 **only** for the committed standalone partition table. A launcher may use a different layout. Do not write to the board until backup, security and power checks have been performed and an operator has verified the full flashing procedure.

The integration test uses fake credentials only, generates a real NVS image, starts a local TLS server and exercises the host client with correct hostname/token and rejection of wrong hostname/token. It does not execute ESP-IDF firmware or prove the generated NVS image is accepted by the board. No private test artifacts are uploaded.
