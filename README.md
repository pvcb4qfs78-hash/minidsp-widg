# miniDSP WI-DG for Home Assistant

Control a **miniDSP 2x4 HD** connected to a **miniDSP WI-DG** device from Home Assistant.
Home Assistant talks to the WI-DG directly over your network. You don't need
minidspd, docker, or software running on another computer.

This project is heavily based on
[minidsp-rs](https://github.com/mrene/minidsp-rs) by Mathieu Rene, see
[Thanks](#thanks).

| Control | What it does |
|---|---|
| Volume | Master volume, -127 to 0 dB in steps of 0.5 |
| Mute | Mutes all outputs (on = muted) |
| Input | Analog, TOSLINK or USB |
| Preset | Preset 1 to 4 |
| Remote buttons | Volume up, Volume down (1 dB per press), Mute toggle, Preset 1 to 4 |

The status is read every 15 seconds, so changes made in the miniDSP app or with
the remote show up shortly afterwards.

## Before you start

- You need Home Assistant 2025.6 or newer with [HACS](https://hacs.xyz).
- The miniDSP must be on and connected to the WI-DG by USB.
- Reserve the WI-DG's IP address in your router so that it doesn't change.

Only the 2x4 HD is supported. Setup refuses other models, because their input
numbers can differ. The 2x4 HD must be connected to a WI-DG; no other connections are supported.

## Install

1. Click this button, then open the link in your Home Assistant:

   [![Open this repository in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=pvcb4qfs78-hash&repository=minidsp-widg&category=integration)

   If the button doesn't work, open **HACS**, choose **Custom repositories** from the
   three-dot menu, enter `https://github.com/pvcb4qfs78-hash/minidsp-widg` and choose
   **Integration** as the type. Then find **miniDSP WI-DG** in HACS.
2. Choose **Download**.
3. Restart Home Assistant.
4. Go to **Settings > Devices & services > Add integration** and search for
   **miniDSP WI-DG**.
5. Close the miniDSP app. Home Assistant searches for the WI-DG for up
   to 15 seconds. Choose it from the list, or enter its IP address if it isn't found.

To install without HACS, copy `custom_components/minidsp_widg` into the
`custom_components` folder in your Home Assistant configuration folder, then
continue from step 3.

If the IP address changes later, open the integration, then choose
**Reconfigure** from the entry's three-dot menu.

## Good to know

- **0 dB is the loudest setting.** Take care with the volume slider and with
  automations that change it.
- **Switching presets can change what is sent to your speakers.** Mute first if
  a preset isn't set up for them.
- **The controls may become unavailable while the miniDSP app is open.** The
  integration connects only briefly for each update, and recovers by itself.
- **Anyone on your network can control the WI-DG**, because it has no password.
  Don't make port 5333 reachable from the internet.

## Remote card for a dashboard

The buttons are on the integration's device page. To get a card laid out like a
remote, edit a dashboard, choose **Add card > Manual** and paste this. If you
renamed the entities, change the names here too.

```yaml
type: vertical-stack
cards:
  - type: entities
    title: miniDSP remote
    entities:
      - entity: number.minidsp_volume
        name: Volume
  - type: grid
    columns: 3
    square: false
    cards:
      - type: button
        entity: button.minidsp_volume_down
        name: Volume down
        tap_action: { action: toggle }
      - type: button
        entity: switch.minidsp_mute
        name: Mute
        tap_action: { action: toggle }
      - type: button
        entity: button.minidsp_volume_up
        name: Volume up
        tap_action: { action: toggle }
  - type: grid
    columns: 4
    square: false
    cards:
      - type: button
        entity: button.minidsp_preset_1
        name: "1"
        tap_action: { action: toggle }
      - type: button
        entity: button.minidsp_preset_2
        name: "2"
        tap_action: { action: toggle }
      - type: button
        entity: button.minidsp_preset_3
        name: "3"
        tap_action: { action: toggle }
      - type: button
        entity: button.minidsp_preset_4
        name: "4"
        tap_action: { action: toggle }
```

## Automations and scripts

When you add an action, choose your miniDSP and look under **miniDSP WI-DG**, or
search for the action by name:

| Action | Options |
|---|---|
| Volume up, Volume down | How many dB (1 if left empty) |
| Set volume | -127 to 0 dB |
| Mute, Unmute, Toggle mute | |
| Choose preset | 1 to 4 |
| Choose input | Analog, TOSLINK or USB |

Home Assistant also lists **Press button**. First pick one button, such as *Volume
up*. Used on the whole miniDSP, it initially selects every button, including all four presets; deselect them before choosing the one you want, or your action will press all of the buttons at once!

## If the WI-DG isn't found automatically

Enter its IP address by hand; everything else works the same. The search
listens for the WI-DG's own announcements (UDP port 3999) and tries port 5333 on
up to 254 addresses around Home Assistant's own. It can miss the WI-DG if:

- Home Assistant and the WI-DG are on different networks
- Home Assistant runs in Docker without host networking
- the WI-DG is already set up in Home Assistant (a warning screen will say so)
- the miniDSP app is open or the miniDSP is off

## Known issue

During testing, a 2x4 HD once stopped answering and had to be unplugged and plugged
back in. The likely trigger, how earlier versions searched for the WI-DG, was
changed in 0.3.1, but the cause isn't confirmed. If it happens to you, please report
what happened just before and whether the miniDSP app still worked.

## If it can't connect

Check that the miniDSP is on and that the miniDSP app is fully closed.

If the WI-DG is found but there is no answer, unplug the power of the **miniDSP**
itself for two minutes, plug it back in and try again. If that doesn't help, do the
same with the WI-DG.

If it still fails, run the read-only test, which needs only Python 3.8 or newer:

```
python3 tools/test_widg.py 192.168.1.50
```

It shows the raw messages and explains common connection problems. Include its
output if you report an issue.

## Development

This integration was created entirely in Claude by an enthusiastic user of Home Assistant who uses a miniDSP to manage two subwoofers. Unfortunately said user has very little coding ability and needed Claude to write the code. Use at your own risk!

## Thanks

A big thank you to **Mathieu Rene** ([@mrene](https://github.com/mrene)), the author
of [minidsp-rs](https://github.com/mrene/minidsp-rs), and to everyone who has
contributed to it. This integration is heavily based on their work: how to talk to
the miniDSP and the WI-DG, what each command means and how to find a WI-DG on the
network all come from minidsp-rs. Without it, this project would not exist.

If you want to control your miniDSP from a computer, or need more models or
features, take a look at minidsp-rs.

## License

Apache License 2.0, see [LICENSE](LICENSE). The protocol code is a modified,
partial Python port of [minidsp-rs](https://github.com/mrene/minidsp-rs) by
Mathieu Rene, see [NOTICE](NOTICE). This project is not affiliated with or
endorsed by miniDSP.
