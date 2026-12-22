"""Connect the board to a WiFi network (station mode) and print its IP address.

The password is never printed or logged, also not on a failure.
On the PC (fake ESP) this module is not used: the fake listens on 127.0.0.1.
"""

import time

CONNECT_TIMEOUT_S = 20
POLL_S = 0.25

NETWORK_HINT = ("the network must be 2.4 GHz (iPhone hotspot: Maximize Compatibility on) "
                "and allow device-to-device traffic")

# (status constant in the network module, reason shown, hint). A constant missing from
# a firmware version is skipped.
_FAILURES = (
    ("STAT_WRONG_PASSWORD", "WRONG_PASSWORD", "check WIFI_PASSWORD in secrets.py"),
    ("STAT_NO_AP_FOUND", "NO_AP_FOUND", "is the network 2.4 GHz, switched on and in range? "
                                        "Is WIFI_SSID exactly right (an iPhone name has a curly ')?"),
    ("STAT_HANDSHAKE_TIMEOUT", "HANDSHAKE_TIMEOUT", "usually a wrong password"),
    ("STAT_ASSOC_FAIL", "ASSOC_FAIL", NETWORK_HINT),
    ("STAT_BEACON_TIMEOUT", "BEACON_TIMEOUT", "the signal was lost"),
    ("STAT_CONNECT_FAIL", "CONNECT_FAIL", NETWORK_HINT),
)


class WifiError(Exception):
    """The board could not join the network."""


def connect(ssid, password, timeout_s=CONNECT_TIMEOUT_S, log=print, network=None, sleep=time.sleep):
    """Join the network and return the board's IP; raise WifiError with the reason.

    network and sleep can be replaced in tests; on the board they are the real ones.
    """
    if network is None:
        import network
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        log("WIFI connecting ssid={}".format(ssid))
        wlan.connect(ssid, password)
        waited = 0.0
        while not wlan.isconnected():
            status = wlan.status()
            for constant, reason, hint in _FAILURES:
                if getattr(network, constant, None) == status:
                    raise WifiError("WIFI FAIL ssid={} reason={} ({})".format(ssid, reason, hint))
            if waited >= timeout_s:
                raise WifiError("WIFI FAIL ssid={} reason=TIMEOUT after {} s, status {} ({})".format(
                    ssid, timeout_s, status, NETWORK_HINT))
            sleep(POLL_S)
            waited += POLL_S
    ip = wlan.ifconfig()[0]
    log("WIFI OK ssid={} ip={}".format(ssid, ip))
    return ip
