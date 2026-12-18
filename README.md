# LG NetCast Plus

A Home Assistant custom integration for older **LG NetCast** TVs (NetCast 3.0 / 4.0,
roughly 2012–2014 models, e.g. the `47LA6608`). It talks to the TV's local
ROAP/UDAP network interface on port 8080 — no cloud, local polling only.

It was built and tested against an **LG 47LA6608-ZA** (NetCast 4.0, firmware
V04.28.17).

## What it adds over the built-in `lg_netcast` integration

The core integration gives you power/volume and a live picture. This one adds
the two things that need the device's labelled lists:

- **Labelled input selection** — the TV's own input list including the names you
  gave each source (e.g. *HDMI3 "Amazon FireTV"*), not just generic slots.
- **App launch** — start installed apps (Netflix, YouTube, …) straight from the
  source dropdown, via the TV's `AppExecute` command.

Both appear in a single `media_player` entity's **source** list: inputs first,
then apps.

## Features

- `media_player` entity with:
  - **Select source** — inputs and apps in one list
  - **Volume** — up / down / mute and an absolute **slider**. NetCast has no
    set-volume command, so a slider target is reached by sending the matching
    number of volume-key presses (shown optimistically so it does not snap back).
  - **Play / pause / stop** and **next / previous** (channel up / down)
  - **Live screen image** as the entity picture (fetched on demand)
  - **Channel / programme info** (`media_channel`, `media_title`) on a TV tuner
  - **Turn off** (sends the power key)
- `remote` entity that sends **any key** of the remote control
  (`up`, `down`, `left`, `right`, `ok`, `back`, `home_menu`, `exit`,
  `channel_up`, number keys, coloured keys, `play`/`pause`, …). Commands are
  case-insensitive and accept spaces or dashes, e.g.:

  ```yaml
  action: remote.send_command
  target:
    entity_id: remote.lg_netcast_tv_remote
  data:
    command:
      - home menu
      - down
      - ok
    num_repeats: 1
    delay_secs: 0.4
  ```

  The full list of key names is in [`api.py`](custom_components/lg_netcast_plus/api.py)
  (`KEYS`); a raw numeric code also works. Besides keys, the command
  `terminate_app:<auid>` closes a running NetCast app (the counterpart of the
  app launch above), and `video_3d` toggles the TV's 3D mode.
- State by polling every 10 s (the TV has no usable event push). When the TV is
  off it reports `off`; the input and app lists are cached across power cycles.

> NetCast TVs cannot be powered **on** over the network, so neither entity
> offers turn-on.

## Installation (HACS, custom repository)

1. HACS → three-dot menu → **Custom repositories**.
2. Add this repository URL, category **Integration**.
3. Install **LG NetCast Plus**, then restart Home Assistant.

Or copy `custom_components/lg_netcast_plus/` into your HA `config/custom_components/`
folder manually and restart.

## Setup

1. Switch the TV on.
2. Settings → Devices & Services → **Add Integration** → *LG NetCast Plus*.
3. Enter the TV's IP address. A 6-digit code appears on the screen.
4. Enter that code.

## Notes & limitations

- The TV must be reachable to pair. Pairing is one-time; the session token is
  stored and refreshed automatically.
- When the TV is **off** it is unreachable on the network. The player then
  reports `off` (it does not go *unavailable*, so it stays in the UI) and every
  command is a no-op — pressing a button is logged at debug, never an error.
  NetCast cannot be powered on over the network, so there is no turn-on.
- The sound output (TV speakers / external) is tracked internally by the TV but
  is **not** exposed over the network, so it can't be read or switched here.
- NetCast is push-based for events but the handshake isn't implemented; state is
  polled instead. This is the same approach the `pylgnetcast` library uses.

## License

MIT.
