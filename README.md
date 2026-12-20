# Acer TravelMate P614-51-G2: internal speakers fix for Linux

Fixes **no sound from the internal speakers** on the Acer TravelMate P614-51-G2
(Realtek ALC295 codec, subsystem ID `1025:141D`) under Linux.

The symptom: the 3.5 mm headphone jack and HDMI audio work, the system shows audio
playing on the "Speaker" output, volume meters move, but the speakers stay completely silent.
No kernel `model=` quirk, pin retasking, GPIO toggling or simple COEF tweak fixes it.
The same issue has been reported upstream since 2020 without a solution
([alsa-devel](https://www.spinics.net/lists/alsa-devel/msg111110.html),
[thesofproject/sof#3058](https://github.com/thesofproject/sof/issues/3058)).

This fix makes the speakers work while keeping the headphone jack, jack auto-switching,
the internal digital microphones (SOF) and suspend/resume working.

## Contents

- [Supported hardware](#supported-hardware)
- [Root cause](#root-cause)
- [How the fix works](#how-the-fix-works)
- [Requirements](#requirements)
- [Installation](#installation)
- [Verification](#verification)
- [Uninstallation](#uninstallation)
- [Troubleshooting](#troubleshooting)
- [How the setup sequence was obtained](#how-the-setup-sequence-was-obtained)
- [Technical details](#technical-details)
- [Limitations](#limitations)
- [Disclaimer and license](#disclaimer-and-license)

## Supported hardware

| | |
|---|---|
| Laptop | Acer TravelMate P614-51-G2 (BIOS Insyde V1.23, board "Piano_CM") |
| CPU / PCH | Intel Core i5-10310U, Comet Lake PCH-LP |
| Audio controller | Intel cAVS / SST `8086:02c8`, subsystem `1025:141d` |
| Codec | Realtek ALC295 `10ec:0295`, subsystem `1025:141d` |

Check your codec:

```bash
cat /proc/asound/card*/codec#0 | grep -E "Codec|Subsystem Id"
# Codec: Realtek ALC295
# Subsystem Id: 0x1025141d
```

The script only touches a codec whose vendor ID is `0x10ec0295` **and** subsystem ID is
`0x1025141d`. On any other hardware it does nothing.

The Acer extension of the Windows driver treats subsystem ID `1025:141E` (probably another
P614 variant) the same way as `1025:141D`. That variant is untested. If you have one, the
`SUBSYS` value in `alc295-speaker-fix.py` would need to be adjusted.

## Root cause

On this laptop the speakers are driven by the ALC295's own internal amplifier. Before that
amplifier produces any sound, the codec needs a model-specific setup of its vendor-specific
registers (COEFs), including several **hidden processing nodes (`0x58`, `0x5b`, `0x5c`)**
that are not listed in the codec's widget tree. Linux doesn't perform this setup for this
model. The kernel log shows `ALC295: picked fixup for PCI SSID 1025:0000`, i.e. no quirk.

On Windows, the Realtek driver (6.0.8849.1, `hdxsstacernb.inf`) applies this setup from its
encrypted per-model database (`RTAIODAT.DAT`), selected by the codec subsystem ID.
Interestingly, the older driver package currently offered on Acer's support site
(6.0.1.8648) **does not contain a profile for `1025:141D`**, so with that driver the speakers
are silent on Windows too.

## How the fix works

1. A systemd service (`alc295-speaker-fix.service`) runs at boot, once the sound card appears.
2. `alc295-speaker-fix.py` finds the ALC295 `1025:141D` codec via
   `/sys/class/sound/hwC*D*` and opens its hwdep device (`/dev/snd/hwCxDy`).
3. It sends the codec the 1412 COEF writes from `alc295-1025141d.verbs`, in the same order
   as the Windows driver. These are the writes to nodes `0x20`, `0x58`, `0x5b` and `0x5c`.
4. The sequence includes the headphone amplifier calibration ("HP depop") on node `0x58`.
   The script starts it, **waits until the codec clears the busy bit**, then writes back the
   real result, exactly like the kernel's `alc285_hp_init()`. Without this wait the
   headphone jack would go silent.
5. A `systemd-sleep` hook re-applies the setup after resume. Replaying it again is harmless.

The fix sends no pin, amplifier, routing or power commands. Those stay under the control
of the Linux driver, so jack detection and speaker/headphone switching work as usual.

The codec keeps these settings across warm reboots and the driver's runtime suspend.
They are lost only when power is removed, which is why the setup runs at every boot.

This isn't a kernel module, so there's nothing to rebuild after kernel updates, and it
doesn't depend on the sound server (PipeWire, PulseAudio or plain ALSA).

## Requirements

- Linux with **systemd**
- **python3** (standard library only)
- Kernel with `CONFIG_SND_HDA_HWDEP=y` (enabled in Arch, CachyOS, Ubuntu, Debian, Fedora,
  openSUSE). Check with `ls /dev/snd/hwC*D*`.
- Any HDA driver: SOF (`sof-firmware`, the default here, required for the internal digital
  microphones) or legacy `snd-hda-intel`

## Installation

```bash
git clone https://github.com/San4034/acer-p614-alc295-speaker-fix.git
cd acer-p614-alc295-speaker-fix
sudo ./install.sh
```

The installer copies:

| File | Installed to |
|---|---|
| `alc295-speaker-fix.py`, `alc295-1025141d.verbs` | `/usr/local/lib/alc295-speaker-fix/` |
| `alc295-speaker-fix.service` | `/etc/systemd/system/` (enabled) |
| `alc295-speaker-fix.sleep` | `/usr/lib/systemd/system-sleep/alc295-speaker-fix` |

It also applies the fix immediately, so the speakers should work right away without a reboot.

## Verification

```bash
journalctl -b -u alc295-speaker-fix
# ... applied 1412 verbs to /dev/snd/hwC0D0, headphone calibration: ok
```

Then check that:

- sound comes from the speakers;
- plugging headphones in switches output to them, and unplugging switches back;
- after suspend/resume and after a full power-off both still work.

## Uninstallation

```bash
sudo ./install.sh --uninstall
```

Then **fully power off** the laptop. A plain reboot is not enough, because the codec keeps
the settings until power is removed.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Log says `ALC295 1025:141D not found` | Wrong codec / different laptop variant: compare with [Supported hardware](#supported-hardware). |
| `headphone calibration: timeout` | Rare. Run `sudo systemctl restart alc295-speaker-fix` with nothing plugged into the jack. |
| Speakers silent right after install | Check the "Speaker" output is selected and unmuted (`wpctl status`, `alsamixer`). |
| `/dev/snd/hwC*D*` missing | The kernel lacks `CONFIG_SND_HDA_HWDEP`. |
| Speakers work but headphones are silent | You're running an old version of the script without the calibration wait; update. |

## How the setup sequence was obtained

The register writes can't be extracted from `RTAIODAT.DAT` directly (it's encrypted),
so they were captured from the running Windows driver:

1. Windows 10 ran in a QEMU/KVM virtual machine, with the laptop's real HD Audio
   controller (`00:1f.3`) passed through via VFIO. It was presented to the guest as a
   standard HDA controller (`x-pci-class-code=0x040300`) so that the Windows HDAudio bus
   driver could drive it without the Intel SST DSP stack.
2. Realtek driver 6.0.8849.1 was force-installed in the VM. With it the laptop speakers
   **played sound in the VM**; with the 6.0.1.8648 package they did not.
3. QEMU's `vfio_region_write` trace (with `x-no-mmap=true`) recorded the driver's writes to
   the controller registers. A small script followed the CORB write pointer and read every
   new codec command from guest memory through QMP.
4. The initialization sequence was compared with the silent driver version, filtered
   to the COEF writes, and replayed on bare-metal Linux from a cold (powered-off) codec:
   - the 7 values that differ in the final state are **not** enough;
   - all 1412 COEF writes in order **are** enough;
   - replaying without waiting for the HP depop calibration silences the headphone jack.

## Technical details

Final register values that differ from a cold codec after the setup (`node[index]`):

| Register | Cold | After setup |
|---|---|---|
| `0x20[0x10]` | `0x0020` | `0x0320` |
| `0x20[0x1a]` | `0x810b` | `0x8f4b` |
| `0x20[0x31]` | `0xd200` | `0xd2c0` |
| `0x20[0x45]` | `0xc689` | `0xd289` |
| `0x20[0x4a]` | `0x2010` | `0x20e0` |
| `0x20[0x63]` | `0xc000` | `0xcf00` |
| `0x20[0x67]` | `0x0000` | `0x1000` |
| `0x58[0x1d]` | `0x0000` | `0x00ff` |
| `0x5c[0x10]` | `0x3e28` | `0x3ea8` |
| `0x5c[0x7d]` | `0x060e` | `0xf68e` |
| `0x5c[0x7f]` | `0x2028` | `0xe8a8` |
| `0x5c[0x81]` | `0x8017` | `0xbfd7` |

Writing only these values doesn't enable the speakers. The full ordered sequence is
needed, which suggests intermediate writes trigger internal procedures in the codec.

Commands are sent with the hwdep ioctl `HDA_IOCTL_VERB_WRITE` (`0xC0084811`). The verbs file
stores raw CORB entries (`0xCNNVVVVV`); see the comment at the top of
`alc295-1025141d.verbs`.

A proper upstream fix would be a kernel quirk for `SND_PCI_QUIRK(0x1025, 0x141d, ...)`
performing this sequence. Because the sequence is long and its individual registers are
undocumented, this userspace replay is the practical solution for now.

## Limitations

- **systemd only.** On distributions without systemd (Void, Artix, Alpine, Gentoo/OpenRC),
  run `alc295-speaker-fix.py` from your init system at boot and from a resume hook
  (elogind/acpid). The script itself doesn't depend on systemd.
- **Immutable distributions** (Fedora Silverblue/Kinoite, SteamOS, NixOS): `/usr` is
  read-only, so the sleep hook can't be installed as is. Adapt the paths or use the
  distribution's own configuration mechanism.
- Tested only on Acer TravelMate P614-51-G2 with codec subsystem ID `1025:141D`.

## Files

| File | Purpose |
|---|---|
| `alc295-speaker-fix.py` | Finds the codec and replays the setup, with the HP calibration wait |
| `alc295-1025141d.verbs` | The 1412 captured COEF writes |
| `alc295-speaker-fix.service` | systemd unit, runs at boot |
| `alc295-speaker-fix.sleep` | systemd-sleep hook, re-applies after resume |
| `install.sh` | Installer / uninstaller |

## Disclaimer and license

This project writes undocumented vendor registers of the audio codec. It has been tested
on the hardware listed above, but use it at your own risk. Removing power resets
everything it changes.

The verbs file contains only codec register addresses and values observed on the bus.
It contains no code or files from the Realtek driver.

Not affiliated with Acer, Realtek or Intel. Licensed under the [MIT License](LICENSE).
