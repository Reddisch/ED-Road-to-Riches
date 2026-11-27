# ED Road to Riches

[Deutsch](README.de.md) | **English**

A desktop companion for exploring in **Elite Dangerous**: plots a "Road to Riches" route with
[Spansh](https://spansh.co.uk/riches), follows your progress from the game's journal files, ticks off
scanned planets and puts the next system on the clipboard for the galaxy map. A second, large window is
made for VR – mirrored into the cockpit by [ED Overlay Board](https://github.com/Reddisch/ED-Overlay-Board)
and usable with controllers, hand tracking or your joystick.

> **Unofficial tool.** Not affiliated with or endorsed by Spansh or Frontier Developments. Routes are
> calculated by the Spansh website; please use it considerately (see [Spansh data](#spansh-data-and-privacy)).

![Main window with a route in progress: settings on the left, route manifest with ticked systems and bodies on the right](docs/screenshots/main_en.png)

> **Note:** This program was created with the help of AI (Claude by Anthropic) – code and texts.

## Features

- **Road to Riches routes from Spansh** with all options of the Spansh page (radius, number of systems,
  mapping value, Thargoid space, loop, arrival distance, minimum scan value)
- **Progress from the journals:** a jump into a route system marks it reached, scans (or DSS mapping)
  tick off planets, the next open system is copied to the clipboard automatically
- **Skips what you already have:** a scan log of all scanned / mapped planets – also imported from all
  your old journals on the first start – removes known bodies from new routes
- **Route survives a restart** and continues where you left off
- **VR window** with large text and buttons for ED Overlay Board: tap a system to copy it, ◀ / ▶ for the
  next target, follow mode
- **Joystick and keyboard** control of the VR window while you look at it; Elite loses the focus
  meanwhile so it does not see the same buttons. A hotkey brings Elite back to the front at any time
- **Sound** when a system is copied
- **German and English** interface, switchable in the main window
- **CSV export** (opens directly in Excel)
- Python standard library only – no installation of packages

## Requirements

- Windows 10 or 11
- [Python](https://www.python.org/downloads/) 3.10 or later (with Tcl/Tk, included in the normal installer)
- Elite Dangerous (the journals are read from `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous`)
- For VR: [ED Overlay Board](https://github.com/Reddisch/ED-Overlay-Board) – version
  [0.5.0](https://github.com/Reddisch/ED-Overlay-Board/releases) or later for the joystick control
  (it publishes which window you are looking at).

## Start

Download the repository (*Code → Download ZIP*) or clone it, then:

```powershell
python app.py          # main window only
python app.py --vr     # main window + VR window
```

`start_vr.bat` starts both windows without a console window (`pythonw app.py --vr`).

## Main window

1. Enter the **source system** (or **◎ FROM GAME**: current system and the ship's jump range from the
   journals) and the **jump range**. *Follow current system* keeps the source field on the system you are in.
2. Adjust the search options if you like and choose **CALCULATE ROUTE**. Spansh needs a few seconds up to
   a minute.
3. The **route manifest** shows every system with its bodies, type, terraforming, distance from the
   arrival star and scan / mapping value. Click a system (or a body) to **copy the system name** – in the
   galaxy map: click search, Ctrl+V, Enter.

| Option | Meaning |
| --- | --- |
| Destination (optional) | end the route near this system |
| Jump range LY | your ship's maximum jump range |
| Search radius LY | how far from the direct line systems may be |
| Max. systems | number of systems in the route |
| Max. arrival LS | ignore bodies farther from the arrival star |
| Min. scan value CR | only bodies worth at least this much |
| Use mapping value (DSS) | rate (and tick off) bodies by their mapping value |
| Avoid Thargoid space / Loop back to source | as on Spansh |
| Sound when a system is copied | short sound on every copy |

Number inputs accept `65,5` and `65.5`. Distances are whole light seconds, credits use `.` as thousands
separator. **EXPORT CSV** saves the route (`;`-separated, for Excel); **CLEAR ROUTE** discards it and its
progress.

### Progress tracking

The app follows the newest journal file all the time. A jump into a route system marks it reached (◉) and
copies the next open system. A body is ticked (✓) after a `Scan` – or, with *Use mapping value*, after the
DSS mapping. A system is complete when all of its route bodies are ticked; systems without bodies are
complete once reached. Only jumps made after the route was plotted count – also jumps made while the app
was closed.

When a new route arrives, bodies already in the scan log are removed and systems left without new bodies
are skipped (their jumps are added to the next stop).

## VR window

![VR window: next target with its value and jumps, route list and bodies, large buttons for VR](docs/screenshots/vr_en.png)

**VR WINDOW** in the main window (or `--vr`) opens a second window titled **Road to Riches VR** with large
text and buttons, made for being mirrored into VR. Messages appear in the window itself instead of dialogs.
It works through the route plotted on the desktop:

- **◀ / ▶** – previous / next target, copied to the clipboard
- **tap a system** in the list – copies its name only (the target stays)
- **◎ FROM GAME** – current system from the journals
- **FOLLOW** – the source field follows your jumps

The card at the top shows the target with its bodies left, scan and mapping value and jumps; the list on
the right shows its bodies.

### Setting up ED Overlay Board

Add a window in ED Overlay Board's settings (or in its `config.json`):

```json
{
  "name": "Road to Riches",
  "type": "window",
  "titleContains": "Road to Riches VR",
  "hideTitleBar": true,
  "forwardClicks": true,
  "dragScroll": true,
  "position": [0.0, -0.1, -0.7],
  "rotation": [-15.0, 0.0, 0.0],
  "width": 0.6
}
```

The VR window keeps itself *always on top* of the desktop without taking the focus – Tk only accepts
clicks where its window is really visible. Do not minimize it: Windows cannot capture minimized windows.

### Joystick and keyboard

While you look at the VR window in VR, it can be used with the joystick. The blue focus is on one of three
places: the **route list**, **◎ FROM GAME** or **FOLLOW**.

| Input (default) | Action |
| --- | --- |
| Hat up / down | browse the list (the focus moves to the list) – nothing is copied |
| Hat left / right | move the focus between list, FROM GAME and FOLLOW |
| Trigger (button 1) | on the list: copy the highlighted system; on a button: press only that button |
| FOCUS ELITE (not set) | bring the Elite window to the front – any time, also without the VR window |

**JOYSTICK** in the main window opens the dialog to change this: **LEARN** takes a joystick button, a hat
direction or a **key combination** (e.g. Ctrl+Alt+E). There you also set the window name used in ED
Overlay Board (empty = any name containing "riches").

**Focus:** Windows gives joystick input to every program, but Elite ignores it while it does not have the
focus. With *Take the focus from Elite meanwhile* (on by default) the app takes the focus after you have
looked at the VR window for half a second – the window shows `◆ JOYSTICK · ELITE PAUSED` – and gives it
back 0.3 s after you look away, or when the window or the app is closed. Before that (`◇ JOYSTICK …`)
the joystick does nothing in the window, so no input is used twice; a short glance does not take Elite's
controls away. While the window has the focus Elite ignores **all** input, including the throttle – keep
that in mind outside supercruise. Without the option, Elite sees the window's buttons too; then use
buttons that are unbound in the game.

Keys are read system-wide, so Elite sees a key combination too while it has the focus. Limits of the
Windows joystick API: one hat and 32 buttons per device; a hat that reports as buttons works as well.

## Language

The interface is available in **German and English**. Switch it with **SPRACHE: DEUTSCH /
LANGUAGE: ENGLISH** at the top of the main window – the only place; the VR window and the dialog follow.
Everything is rebuilt at once, the form, route and progress stay. The choice is saved; on the first start
the language of Windows is used. System, body and planet type names are not translated. The VR window
keeps its title "Road to Riches VR" in both languages, ED Overlay Board finds it by that title.

## Sound

Every time a system name is copied a short "target locked" sound plays. It is the file `copy_sound.wav`
in the data folder (created on first use) – replace it with your own `.wav` if you like.

## Files

Data folder `%USERPROFILE%\ED Road to Riches\`:

| File | Content |
| --- | --- |
| `current_route.json` | the active route and its progress (restored on start) |
| `scan_log.csv` | every scanned / mapped planet (`;`-separated, opens in Excel) |
| `joystick.json` | joystick / key bindings and focus option |
| `copy_sound.wav` | the copy sound |

The form, the sound option and the language are saved in `%USERPROFILE%\.ed_road_to_riches.json`.

## Spansh data and privacy

Routes are calculated by [Spansh](https://spansh.co.uk), a free community service run by a volunteer.
Spansh has no published API; this app sends the same request as the Road to Riches page of the website.
It only contacts Spansh when you choose **CALCULATE ROUTE** (then it asks for the result every 2 seconds
until it is ready) and identifies itself as `ED-Road-to-Riches/<version>` with a link to this project.
Sent are the route settings from the form – nothing else. The journals, the scan log and all settings
stay on your PC. If you like the routes, consider supporting Spansh.

## Development

```text
app.py          main window, VR window, joystick dialog, Spansh client, journal tracking
vr_input.py     joystick (WinMM), keyboard, gaze from ED Overlay Board, click hook, focus switching
i18n.py         German / English texts
test_*.py       unit tests: python -m unittest
```

The VR window reads clicks straight from the window messages of its buttons and list (`ClickHook`):
ED Overlay Board sends clicks as posted messages, and Tk takes the button state for those from the real
mouse, so plain `tk.Button`s would miss some of them.

## License

[MIT](LICENSE). Elite Dangerous is a trademark of Frontier Developments plc. This project is not
affiliated with Frontier Developments or Spansh.
