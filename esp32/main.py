"""The board's program: join the WiFi network, then serve the allocator over TCP.

MicroPython runs /main.py at every boot, so this file is copied to the root of the
board's flash (README, "ESP32 deployment"). Everything it prints goes to USB serial;
read it with: mpremote connect COMx repl
"""

from server import DEFAULT_PORT, AllocatorServer
from wifi import WifiError, connect

REMIND_S = 10  # while no PC is connected, print the address again this often


def main():
    try:
        import secrets
    except ImportError:
        print("ERROR secrets.py is missing: copy esp32/secrets.example.py to esp32/secrets.py, "
              "fill it in, and copy it to the board")
        return
    port = getattr(secrets, "PORT", DEFAULT_PORT)
    try:
        ip = connect(secrets.WIFI_SSID, secrets.WIFI_PASSWORD)
    except WifiError as error:
        print(error)
        return
    print("READY on the PC run: python -m src.simulator run --allocator remote --host {} --port {}".format(
        ip, port))
    AllocatorServer(host="0.0.0.0", port=port, remind_s=REMIND_S, advertise=ip).serve_forever()


if __name__ == "__main__":
    main()
