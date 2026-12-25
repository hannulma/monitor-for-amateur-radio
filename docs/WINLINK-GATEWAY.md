# Your own Winlink packet gateway (RMS) – guide

🇫🇮 [Suomeksi](WINLINK-GATEWAY.fi.md)

This guide explains what setting up your own 2 m (or 70 cm) packet gateway takes and in what order to do things.
A gateway (RMS, Radio Mail Server) relays Winlink messages from nearby stations from the radio to the Winlink
servers (CMS) over the internet. Monitor for Amateur Radio does not act as a gateway itself, but it monitors your
gateway (Winlink → Gateway monitoring) and logs your own connections.

> Running a gateway is a commitment: Winlink expects the gateway to be on the air around the clock, its software
> to be kept up to date and the sysop to read the gateway's email daily.

## 1. Permissions

**Radio licence.** A gateway runs without an amateur directly supervising it, so it is an automatic station.

- **In Finland** an automatic station needs a separate Traficom radio licence. Apply with form **T107**
  (automatic station in amateur radio traffic, type *Digipeater/node* or *Postbox/cluster*) through **SRAL**.
  The frequency is agreed at the same time; ask SRAL and the local packet community which frequency is used in
  your area.
- **In other countries** check your licensing authority's and national society's rules for automatic or
  unattended stations.

**Winlink approval (sysop).**

1. Use Winlink as an ordinary user first (for example with Pat from this app's Winlink tab).
2. The gateway callsign (usually your callsign with SSID **-10**, e.g. `OH2ABC-10`) needs its own active Winlink
   account and password. Winlink's approval is set on the base callsign (without SSID).
3. Log in at winlink.org with the gateway callsign and fill in the **RMS Authorization request** form
   ([Join the Gateway Sysop Team](https://winlink.org/content/join_gateway_sysop_team)). On the form you agree to the
   *Sysop Guidelines*.
4. Wait for the confirmation email. An administrator marks your callsign as an authorized gateway; until then the
   Winlink servers do not accept your gateway's connections.

## 2. Hardware

- A **radio** for the packet frequency (2 m or 70 cm), preferably dedicated and rated for continuous use. Low power and
  a good antenna work better than high power.
- A **modem:** a sound card interface (e.g. Digirig, SignaLink or the radio's USB audio) with the software TNC
  [Direwolf](https://github.com/wb2osz/direwolf), or a hardware TNC (KISS).
- A **computer** for 24/7 use, e.g. a Raspberry Pi or a small old PC, and a **permanent internet connection**.
- **Backup power** (UPS) and automatic start after a power cut.

## 3. Software

| Operating system | Gateway software | Modem |
|---|---|---|
| Linux (incl. Raspberry Pi) | **LinBPQ** (G8BPQ) – recommended | Direwolf (KISS or AGWPE) |
| Windows | **RMS Packet** (from Winlink) or BPQ32 | Direwolf or soundmodem (AGWPE) |

**Note for Linux:** the Linux kernel's own AX.25 support was removed from the kernel in April 2026 (Linux 7.1). The
old *Linux RMS Gateway* (rmsgw) needs the kernel's AX.25 interfaces, so it does not work on new kernels. LinBPQ and
Direwolf run in user space (KISS/AGWPE) and are not affected.

**LinBPQ outline** (full guide by John Wiseman G8BPQ:
[Setting up a Raspberry PI RMS Gateway using LinBPQ](https://www.cantab.net/users/john.wiseman/Documents/LinBPQ_RMSGateway.html)):

1. Install Direwolf, set the callsign (`MYCALL OH2ABC-10`), the sound device and `MODEM 1200` in `direwolf.conf`,
   and check that Direwolf hears the frequency and transmits (PTT).
2. Install LinBPQ and write `bpq32.cfg`: the node callsign, Direwolf's KISS or AGWPE port as the radio port and an
   **RMS port** (CMS connection, gateway callsign and Winlink password, locator and frequency).
3. Start Direwolf and LinBPQ automatically (systemd services, Direwolf first).
4. Test from another station: in Pat connect to `ax25-agwpe:///OH2ABC-10` (or a packet session to your gateway
   in Winlink Express). A message should get through.

**On Windows** install RMS Packet from Winlink's downloads (*Sysop Programs*) and connect it to Direwolf or
soundmodem over AGWPE. Winlink's guide: *RMS Packet Station – Setup* (Winlink FAQ).

## 4. Going live and monitoring

- The gateway reports its status (callsign, frequency, software version, locator) to Winlink regularly and appears on
  Winlink's gateway map and list ([Live System Information](https://winlink.org/RMSChannels)) within a few hours.
- Add the gateway to this app: **Winlink → Gateway monitoring → Monitored gateways** (`OH2ABC-10`). The app alerts
  on the desktop and, if you want, on the radio when the gateway stops reporting or drops off Winlink's list.
- Read the gateway's Winlink email and the Winlink administrators' announcements (*Winlink_Programs_Group*).
- Tell your local club and national society about the gateway so that others can find it.

## Sources

- Winlink: [Join the Gateway Sysop Team](https://winlink.org/content/join_gateway_sysop_team),
  [Sysop Software](https://winlink.org/node/21)
- G8BPQ: [LinBPQ RMS Gateway](https://www.cantab.net/users/john.wiseman/Documents/LinBPQ_RMSGateway.html)
- Traficom: form T107 (automatic station in amateur radio traffic), [lomakkeet.traficom.fi](https://lomakkeet.traficom.fi/)
- AX.25 and Linux 7.1: [AMPRNet wiki: AX.25 on Linux](https://wiki.ampr.org/wiki/AX.25_on_Linux)
