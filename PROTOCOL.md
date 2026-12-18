# LG NetCast network protocol (ROAP/UDAP)

Reference for the local network interface this integration speaks, as determined
against a real **LG 47LA6608-ZA** (NetCast 4.0, firmware V04.28.17) by read-only
probing and by reading the device's own firmware binary
(`lgap.pak.unlz4.uncramfs/RELEASE`, the HDCP service). This is an
interoperability description for a Home Assistant integration; nothing on the
device is modified, and no firmware or keys are redistributed.

All traffic is plain HTTP on **port 8080**.

## Endpoints

| Path | Purpose |
|------|---------|
| `POST /roap/api/auth` | Pairing: `AuthKeyReq` shows a code on screen, `AuthReq` returns a `<session>` id |
| `POST /roap/api/command` | Commands: `<command><session>..</session><type>..</type>..</command>` |
| `GET /roap/api/data?target=NAME` | Read queries (after pairing) |
| `GET /udap/api/data?target=NAME` | UDAP mirror (used for `applist_get`) |

## Pairing

1. `POST /roap/api/auth` body `<auth><type>AuthKeyReq</type></auth>` → TV shows a 6-digit code.
2. `POST /roap/api/auth` body `<auth><type>AuthReq</type><value>CODE</value></auth>`
   → `<session>…</session>`. The session is cached and re-requested on HTTP 401.

## Commands (`type` in the command XML)

- **`ChangeInputSource`** — `<inputSourceType>` + `<inputSourceIdx>`.
  HDMI1 = type 6 / idx 4, HDMI2 = idx 5, HDMI3 = idx 6.
- **`AppExecute`** — `<auid>` + `<appname>` + `<contentid>`. Must go to
  `/roap/api/command` in the `<command><session><type>` form (the `<api type=...>`
  form returns HTTP 400).
- **`HandleKeyInput`** — `<value>CODE</value>`. POWER = 1, VOL_UP = 24,
  VOL_DOWN = 25, MUTE = 26, EXIT = 412. The full 64-key table (verified against
  pylgnetcast `LG_COMMAND` and the firmware) is `KEYS` in
  [`api.py`](custom_components/lg_netcast_plus/api.py); the `remote` entity
  exposes all of them.

## Read queries (`data?target=`)

Confirmed HTTP 200 (safe to poll):

- `cur_channel` — current input (`inputSourceName`, `labelName`, type, idx) plus
  channel info on a tuner input (`chtype`, `displayMajor`, `chname`, `progName`;
  empty on HDMI/app inputs)
- `screen_image` — the live screen as a JPEG (`image/jpeg`, ~30 KB)
- `volume_info` — `level`, `mute`
- `inputsrc_list` — **labelled** input list (e.g. HDMI3 "Amazon FireTV")
- `applist_get` — installed apps; needs `&type=1&index=1&number=<n>`
- `channel_list`, `context_ui`, `is_3d`

## State changes / events

The TV pushes events (`ChannelChanged`, `VolChVisible`, `CECP_ARCModeChanged`, …)
over an app-to-app session rather than offering a pollable event endpoint
(`GET /roap/api/event` → 404). The app-to-app handshake is not implemented here,
so this integration **polls** the read queries above, like `pylgnetcast`.

## Not available over the network

- **Speaker output** (TV / external / sound bar / headphone) is tracked
  internally by the TV but is not exposed as a query or command — it can only be
  observed indirectly via `CECP_ARCModeChanged` events.
- The TV cannot be powered **on** over the network (only off, via the power key).
