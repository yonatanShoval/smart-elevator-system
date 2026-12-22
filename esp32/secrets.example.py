"""WiFi settings of the board. A template: the real file is esp32/secrets.py (git-ignored).

    copy esp32\\secrets.example.py esp32\\secrets.py     (then fill in your values)

Requirements of the network:
- 2.4 GHz. The ESP32-S3 has no 5 GHz radio. On an iPhone hotspot, turn on
  "Maximize Compatibility" (Settings > Personal Hotspot).
- Device-to-device traffic allowed: the PC connects to the board. Guest networks,
  networks with client isolation and networks with a captive portal (a login page,
  as on most campus networks) do not work.
- WIFI_SSID exactly as the phone shows it. The default name of an iPhone has a
  curly apostrophe (for example "Name’s iPhone"); renaming the phone to plain
  letters (Settings > General > About > Name) avoids typing mistakes.

The PC and the board must join the same network. The board prints its IP after
"WIFI OK"; the password is never printed.
"""

WIFI_SSID = "your-network-name"
WIFI_PASSWORD = "your-password"
PORT = 5050  # TCP port of the allocator server; the PC passes the same --port
