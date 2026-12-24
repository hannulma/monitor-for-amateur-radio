# The app's built-in Direwolf + Digirig (APRS transmit and receive)

*Suomeksi: [GUIDE-DIREWOLF-DIGIRIG.fi.md](GUIDE-DIREWOLF-DIGIRIG.fi.md) · All devices: [COMPATIBILITY.md](COMPATIBILITY.md)*

Monitor for Amateur Radio ships with the [Dire Wolf](https://github.com/wb2osz/direwolf) software modem. When the radio
is connected to the computer through a sound card, the app starts Direwolf itself and writes its configuration – nothing
else to install. This guide uses the [Digirig Mobile](https://digirig.net/) interface, but the same works with other
CM108/CM119-based sound cards (e.g. AllScan) and – apart from PTT – with any sound card.

> Status: 🧪 experimental. Direwolf's CM108 PTT is a well-established feature, but this combination has not yet been
> tested with the app on a real Digirig. Please report your result with *Send feedback / logs*.

## 1. Wiring

- Digirig USB-C → computer. It appears as two devices: a **USB sound card** (CM108) and a **serial port** (CP2102).
- Radio data or microphone port → Digirig AUDIO jack with a radio-specific cable (the Digirig site has wiring diagrams
  for most radios).
- PTT is keyed by default with the sound card's GPIO pin (CM108). Alternatively with the Digirig serial port's RTS line
  if your cable is wired that way.

## 2. Linux: permissions

GPIO PTT uses a `/dev/hidraw*` device that a normal user cannot open by default. Add a udev rule (the same one Direwolf
itself recommends):

```
echo 'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="0d8c", GROUP="audio", MODE="0660"' | sudo tee /etc/udev/rules.d/99-direwolf-cmedia.rules
```

```
sudo udevadm control --reload-rules && sudo udevadm trigger
```

Make sure you belong to the `audio` and (for serial PTT) `dialout` groups:

```
sudo usermod -aG audio,dialout $USER
```

Log out and back in. Windows and macOS need no extra permissions (macOS asks for microphone permission the first time).

## 3. App settings

1. Open **APRS → Settings → Radio and connections** and add a radio.
2. Radio type: **Sound card, packet 1200 (the app's own Direwolf)**.
3. **Sound card (input)** and **Output**: choose the Digirig USB sound card (on Linux usually *USB Audio Device* or
   *USB PnP Sound Device*). If it is missing, press ↻.
4. **Speed:** 1200 (VHF/UHF).
5. **PTT:** *Sound card GPIO (CM108/CM119, e.g. Digirig, AllScan)*. Leave *CM108 device* empty so Direwolf finds it
   itself. (For RTS keying: *Serial port RTS line* and the Digirig serial port, e.g. `/dev/ttyUSB0`.)
6. Allow transmitting for the radio and save.

## 4. Audio levels

1. Tune the radio to the APRS frequency (144.800 MHz in Europe, 144.390 MHz in North America) and wait for packets.
2. The radio's status line shows the **audio level** of heard packets. A good range is about **30–70**. Adjust it on
   Linux with **Audio levels…** (or `alsamixer`), on Windows and macOS in the system sound settings. Don't raise the
   input so high that the level stays above 90.
3. Press **Test transmit**. The app sends a short status packet. Listen on another radio or check
   [aprs.fi](https://aprs.fi/) that it got through. If another station hears it distorted, lower the output level; if
   it is not heard at all while the radio does transmit, raise it.

## Troubleshooting

- **Sound card in use by another program:** only one program can use the sound card at a time. Close NeoAPRS,
  Graywolf, a separate Direwolf or fldigi.
- **Radio does not transmit:** on Linux check the udev rule and groups (step 2). Look in the app's log for Direwolf's
  error (e.g. *Could not open /dev/hidraw…*).
- **Radio stays in transmit:** make sure the radio's VOX is not on at the same time as GPIO or RTS keying.
- **Installation check** on the App tab shows the Direwolf and radio status and the most common fixes.
