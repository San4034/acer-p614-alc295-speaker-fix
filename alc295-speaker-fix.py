#!/usr/bin/env python3
"""Enable the internal speakers of an Acer TravelMate P614-51-G2 (Realtek ALC295, SSID 1025:141D).

Replays the codec COEF setup that the Windows Realtek driver performs and Linux does not.
Finds the matching codec by vendor/subsystem ID and does nothing on any other hardware.
The settings survive codec resets and warm reboots; they are lost only on power-off.
"""
import fcntl, glob, os, struct, sys, time

VENDOR, SUBSYS = 0x10EC0295, 0x1025141D
VERBS = "/usr/local/lib/alc295-speaker-fix/alc295-1025141d.verbs"
IOC = 0xC0084811  # HDA_IOCTL_VERB_WRITE


def read_hex(path):
    try:
        return int(open(path).read().strip(), 16)
    except (OSError, ValueError):
        return None


def find_codec(timeout):
    end = time.time() + timeout
    while True:
        for d in sorted(glob.glob("/sys/class/sound/hwC*D*")):
            if read_hex(d + "/vendor_id") == VENDOR and read_hex(d + "/subsystem_id") == SUBSYS:
                return "/dev/snd/" + os.path.basename(d)
        if time.time() >= end:
            return None
        time.sleep(1)


def main():
    dev = find_codec(timeout=float(sys.argv[1]) if len(sys.argv) > 1 else 30)
    if not dev:
        print("ALC295 1025:141D not found, nothing to do")
        return 0
    verbs = []
    for line in open(VERBS):
        line = line.split("#")[0].strip()
        if line:
            verbs.append(int(line, 16))
    fd = os.open(dev, os.O_RDWR)

    def send(nid, payload):
        buf = bytearray(struct.pack("II", (nid << 24) | payload, 0))
        fcntl.ioctl(fd, IOC, buf)
        return struct.unpack("II", buf)[1]

    def read_coef(nid, idx):
        send(nid, 0x50000 | idx)
        return send(nid, 0xC0000) & 0xFFFF

    # The sequence contains the headphone amplifier calibration ("HP depop") on hidden node 0x58:
    # 0x58[0x00] = 0xf888 starts it, a later write to 0x58[0x00] stores the result. The codec needs
    # time to finish, so wait for the busy bit to clear and write back the real result (as Linux's
    # alc285_hp_init does). Without this wait the headphone output stays silent.
    idx, depop_result, depop_status = {}, None, "not run"
    try:
        for v in verbs:
            nid, v4, payload = (v >> 20) & 0xFF, (v >> 16) & 0xF, v & 0xFFFFF
            if v4 == 5:
                idx[nid] = v & 0xFFFF
            elif v4 == 4 and nid == 0x58 and idx.get(nid) == 0x00:
                val = v & 0xFFFF
                if val & 0x8000:
                    send(nid, payload)
                    res = read_coef(0x58, 0x00)
                    for _ in range(40):
                        if not res & 0x8000:
                            break
                        time.sleep(0.05)
                        res = read_coef(0x58, 0x00)
                    depop_result = res
                    depop_status = "ok" if not res & 0x8000 else "timeout"
                    send(0x58, 0x50000)          # restore index 0 for the next write
                    continue
                if depop_result is not None:
                    payload = 0x40000 | depop_result
                    depop_result = None
            send(nid, payload)
    finally:
        os.close(fd)
    print(f"applied {len(verbs)} verbs to {dev}, headphone calibration: {depop_status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
