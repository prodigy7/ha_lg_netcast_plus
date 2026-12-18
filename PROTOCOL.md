# LG NetCast network protocol (ROAP/UDAP)

Reference for the local network interface this integration speaks, as determined
against a real **LG 47LA6608-ZA** (NetCast 4.0, firmware V04.28.17) by read-only
probing, by a careful live sweep of the command/target namespace (2026-12-18),
and by reading the device's own firmware binary
(`lgap.pak.unlz4.uncramfs/RELEASE`, the HDCP service). This is an
interoperability description for a Home Assistant integration; nothing on the
device is modified, and no firmware or keys are redistributed.

All traffic is plain HTTP on **port 8080**.

The TV distinguishes **unknown** names from **known-but-unavailable** ones, which
makes the namespace enumerable without changing state: an unknown `data?target=`
or command `<type>` returns `ROAPError 404`/`400`, whereas a *known* name that is
merely not deliverable right now returns `406 Not Acceptable` (e.g. `3dmode`
while 3D is off) or `400 Bad Request` for a missing/invalid parameter
(e.g. `applist_get`, `appnum_get`, `fav_list` with no params).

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
- **`AppTerminate`** — `<auid>` — closes a running NetCast app. Accepted
  (`200`); only meaningful while a Smart-TV app is in the foreground.
- **`HandleTouchMove`** (`<x>` + `<y>`) and **`HandleTouchWheel`**
  (`<value>up|down</value>`) — magic-remote **pointer** emulation. Accepted
  (`200`) but they switch the TV into its `TouchPad` UI context, which **only
  applies to the TV's own on-screen UI**. On an HDMI/app input the first pointer
  event instead pops a *"TV input only — switch to a TV input?"* dialog over the
  picture (dismiss with `BACK`/`EXIT`). `HandleTouchClick` (optional `<x>`/`<y>`)
  is accepted (`200`) too and belongs to the same family. Not exposed by the
  integration: disruptive on HDMI, useless off it.

**3D is reachable** even though there is no `3DMode` command (all `Set/Change/
Handle3DMode` forms return `400`): the `VIDEO_3D` key (`HandleKeyInput` code
`400`) **toggles** 3D on/off directly, confirmed by `is_3d` flipping
`false → true → false` across two presses. So 3D can be driven and read back
through the existing key + `is_3d` query; the `3dmode` data target stays
`406 Not Acceptable` even while 3D is on.

Command `<type>` values that are **not** implemented on this TV (all return
`400`, so there is no network path for them): `SetVolume` / `HandleVolume` /
`ChangeVolume` and `SetMute` / `HandleMute` (volume & mute are *only* reachable
through the `HandleKeyInput` keys above — there is no absolute set),
`HandleMouseMove`, `HandlePIP`, `ChangeTVChannel`, `ExecuteSmartShare`.
`HandleChannelChange` is known but returns `400` here because the tuner holds no
stored channels (see below).

## Read queries (`data?target=`)

Confirmed HTTP 200 (safe to poll):

- `cur_channel` — current input (`inputSourceName`, `labelName`,
  `inputSourceType`, `inputSourceIdx`) plus, on a tuner input, the full channel
  block: `chtype`, `sourceIndex`, `physicalNum`, `major`/`displayMajor`,
  `minor`/`displayMinor`, `chname`, `progName`, `audioCh` (all empty/zero on
  HDMI/app inputs)
- `screen_image` — the live screen as a JPEG (`image/jpeg`, ~30 KB)
- `volume_info` — `level`, `mute`, and the range `minLevel` (0) / `maxLevel`
  (100); the integration scales `level / maxLevel`
- `inputsrc_list` — **labelled** input list (e.g. HDMI3 "Amazon FireTV")
- `applist_get` — installed apps; needs `&type=N&index=1&number=<n>`. `type=1`
  (26 here) is the complete user list the integration uses; `type=2` (5, the
  featured/premium subset: Netflix, YouTube, Rakuten TV, LOVEFiLM, Berliner
  Philharmoniker) and `type=3` (21) are overlapping sub-categories — no extra
  apps beyond `type=1`.
- `appnum_get` — app count by category; `&type=1` → `<number>26</number>`. Lets
  a client size an `applist_get` query instead of guessing a large `number`.
- `context_ui` — the current on-screen UI mode (`VolCh` at rest, `TouchPad` when
  the pointer is active, `Menu`, …) — a read-back of what overlay the TV shows.
- `channel_list`, `is_3d` (`<is3D>false</is3D>`; `is_3D` is an accepted alias)
- `fav_list` — favourite **channels**; a known target (not 404) but returns
  `400` here with every parameter combination tried, because the tuner has no
  stored channels to favourite.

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
