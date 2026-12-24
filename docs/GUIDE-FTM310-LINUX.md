# Yaesu FTM-310 + SCU-20 on Linux (receive only)

*Suomeksi: [GUIDE-FTM310-LINUX.fi.md](GUIDE-FTM310-LINUX.fi.md) · All devices: [COMPATIBILITY.md](COMPATIBILITY.md)*

Yaesu's FTM-series APRS radios (FTM-100, 300, 310, 400, 500) print the APRS packets they hear as text to the serial
port on the DATA jack. Monitor for Amateur Radio reads them and shows the stations on the map, the messages and the
coverage – no sound card and no Direwolf needed. Nothing is ever written to the radio, so you cannot transmit this way.
To transmit as well, connect the radio's data or microphone port through a sound card (e.g. HRI-200 or Digirig) and use
the radio type *Sound card, packet 1200*.

This guide was written with an FTM-310DE and an SCU-20 cable on Ubuntu. Other FTM models and the SCU-56 work the same
way; menu names may differ slightly.

## 1. Cable

Connect the SCU-20 to the **DATA** jack on the back of the radio and the USB end to the computer. Check that Linux sees it:

```
ls /dev/ttyUSB* /dev/ttyACM*
```

The port is usually `/dev/ttyUSB0`. If nothing is listed, unplug and replug the cable and look at the messages:

```
sudo dmesg | tail -20
```

## 2. Permission for the serial port

On Linux a normal user can open serial ports when they belong to the `dialout` group:

```
sudo usermod -aG dialout $USER
```

Log out and back in (or restart) so the group takes effect. Check:

```
groups
```

The list must include `dialout`.

## 3. Radio settings

1. Turn APRS on and set the APRS frequency (144.800 MHz in Europe, 144.390 MHz in North America) on the band used for APRS.
2. In the radio's setup menu open **DATA → COM PORT SETTING**:
   - **SPEED: 9600 bps**
   - **OUTPUT: PACKET**
3. If the radio has a **DATA BAND** setting, choose the band where APRS is received.

## 4. App settings

1. Open **APRS → Settings → Radio and connections**.
2. Press **Find my radio**. The app listens on the serial ports (without sending anything) and tells you which port
   carries *Yaesu FTM packet output*. Add the radio found with one click.
3. Or add it by hand: radio type **Yaesu FTM (receive only)**, port `/dev/ttyUSB0`, speed **9600**.
4. Save. The radio's status line shows *Connected*, and heard packets appear as soon as the radio hears APRS traffic.

## Troubleshooting

- **Permission denied:** the user is not yet in the `dialout` group or the group is not in effect – log out and back in.
- **Port busy:** another program (e.g. CHIRP, NeoAPRS or `screen`) holds the port open. Close it.
- **Connected but no packets:** check that OUTPUT is PACKET (not WAYPOINT) and speed 9600 on the radio, and that APRS
  is on the right frequency. The radio's display should show heard stations.
- **brltty takes the port (Ubuntu):** if `dmesg` says `brltty` grabbed the device, remove the braille display service you don't need:

  ```
  sudo apt remove brltty
  ```

- **Installation check:** the App tab's *Installation check* shows the radio status and the most common fixes.
