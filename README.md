<p align="center"><img src="docs/images/banner.png" alt="Benchtop: the free toolkit for DaVinci Resolve"></p>

<p align="center">
  <a href="https://github.com/cinegach/benchtop/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/cinegach/benchtop?color=00aeef&label=release"></a>
  <a href="https://github.com/cinegach/benchtop/actions/workflows/ci.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/cinegach/benchtop/ci.yml?label=tests"></a>
  <img alt="MIT license" src="https://img.shields.io/badge/license-MIT-00aeef">
  <img alt="macOS, Windows, Linux" src="https://img.shields.io/badge/macOS%20%C2%B7%20Windows%20%C2%B7%20Linux-1b1f2a">
  <a href="https://github.com/cinegach/benchtop/issues?q=is%3Aopen+label%3A%22good+first+issue%22"><img alt="Good first issues" src="https://img.shields.io/github/issues/cinegach/benchtop/good%20first%20issue?color=4fe0a6&label=good%20first%20issues"></a>
</p>

Benchtop is one app with five tools for the jobs editors either pay a monthly plugin for or do by hand:

- **Silence and filler cutter.** Finds dead air (and "um", "uh") in your dialogue and builds a tightened timeline. Your original timeline is never touched.
- **Shot Puller.** Turns markers into shot codes, source timecode with handles, a CSV, an EDL, a printable pull sheet with thumbnails, and the plates.
- **Deliverables pack.** One master in. Web, vertical, 4:5, square, review copy, WAV, MP3 and a poster frame out, all named the same way.
- **Media doctor.** Finds offline media, tells you which drive isn't plugged in, searches your folders, and relinks.
- **Auto Color** (preview). Reads each shot's camera and log curve, balances and matches it, and checks it before you see it, on nodes labeled by what they do.

It works live with **Resolve Studio**, and with **Resolve Free** through timeline files. Resolve 21.1 moved Python scripting to Studio; Benchtop's Free mode doesn't need it.

<p align="center"><img src="docs/images/demo.gif" alt="Benchtop running each tool on a sample project" width="900"></p>

## Download

| macOS | Windows | Linux |
| --- | --- | --- |
| [Apple silicon and Intel `.dmg`](https://github.com/cinegach/benchtop/releases/latest) | [`BenchtopSetup.exe`](https://github.com/cinegach/benchtop/releases/latest) | [`.tar.gz`](https://github.com/cinegach/benchtop/releases/latest) |

ffmpeg comes inside the app. Nothing else to install.

Website: **[cinegach.github.io/benchtop](https://cinegach.github.io/benchtop)**

## Install in three steps

1. **Install.** Mac: open the `.dmg` and drag Benchtop to Applications. Windows: run `BenchtopSetup.exe`. Linux: unpack and run `./install.sh`.
2. **Open Benchtop once.** It adds itself to Resolve's **Workspace › Scripts** menu.
3. **Studio only:** in Resolve, set **Preferences › System › General › External scripting using** to **Local**, then restart Resolve. Benchtop connects on its own and shows `Live · Studio`.

### Resolve Free: the round trip

1. In Resolve: **File › Export › Timeline › FCPXML** (or OpenTimelineIO).
2. In Benchtop: choose that file and run the tool.
3. In Resolve: **File › Import › Timeline** and pick the file Benchtop wrote, for example `Interview - Cut.fcpxml`.

## The tools

### Silence and filler cutter

<img src="docs/images/silence.png" alt="Silence Cutter with stats and waveform" width="100%">

- Three paces (Tight, Natural, Gentle) or your own settings: threshold, shortest pause, breathing room, shortest keep.
- Auto threshold reads your room tone and sets the level between it and your speech.
- **Analyze** shows every cut on the waveform before anything changes.
- Studio builds `<timeline> - Cut` next to your edit, or drops markers on the cuts so you can review first. Free writes `<timeline> - Cut.fcpxml`.
- Filler words use an on-device speech engine ([faster-whisper](https://github.com/SYSTRAN/faster-whisper), about 145 MB, downloaded once from Settings). No audio leaves your machine.
- Keeps source timecode, handles clips whose frame rate differs from the timeline, and works with both `endFrame` conventions Resolve has shipped.

### Shot Puller

<img src="docs/images/vfx.png" alt="Shot Puller with shot thumbnails" width="100%">

- Shots from markers of one color, a clip color, or a dedicated VFX track.
- Shot codes you control: prefix, start, step, digits (`SH010`, `SH020`, ...). Markers named with a shot code (like `SH045` or `VFX_120`) keep it; other markers use the numbering settings.
- Handles from 0 to 24 frames.
- Writes `pull_list.csv`, `vfx_pull.edl`, a printable `pull_sheet.html` with thumbnails, and optional plates (ProRes 4444 or EXR).
- Studio renders plates through Resolve's render queue, exactly as the timeline plays. Free cuts them from the camera files with ffmpeg, ungraded. BRAW, R3D and ARRIRAW are listed for you to render in Resolve with the EDL.

### Deliverables pack

<img src="docs/images/deliver.png" alt="Deliverables with the files it made" width="100%">

- Web 1080p and 4K, X 720p, Reels / TikTok / Shorts 9:16, Feed 4:5, Square, a small review copy, WAV 24-bit, MP3 320, and a poster frame.
- Social versions reframe three ways: blur fill, crop, or fit.
- One naming pattern for everything: `{title}_{deliverable}_{size}_v{version}`, with `{date}` available.
- Optional −14 LUFS loudness for the social versions.
- Studio can render the ProRes 422 HQ master from your timeline first.

### Media doctor

<img src="docs/images/doctor.png" alt="Media Doctor showing a disconnected drive and a found file" width="100%">

- Studio scans the whole media pool. Free scans an exported timeline.
- Names the drive that isn't connected before it searches anything.
- When a file name exists in several places, it prefers the copy whose folders match the original path, and asks you when it can't tell.
- Optional matching across formats (an `.mxf` for a missing `.mov`).
- Studio relinks in place. Free writes `<timeline> - Relinked.fcpxml` to import.

### Auto Color (preview)

<img src="docs/images/color.png" alt="Auto Color with before and after previews and QC results" width="100%">

- Detects the camera from file names, metadata and Resolve's camera fields: Sony S-Log3, ARRI LogC3 and LogC4, Panasonic V-Log, Canon Log 3, Blackmagic Film Gen 5, RED Log3G10, Apple Log, DJI D-Log, Fujifilm F-Log2, Nikon N-Log, or Rec.709. Pick it yourself when the metadata is missing.
- Grades in DaVinci Wide Gamut / Intermediate or ACEScct. Picks a node tree per shot (serial, a parallel skin split for interviews, or a layered sky for exteriors) and puts each correction on its own labeled node: `EXPOSURE`, `BALANCE`, `CONTRAST`, `SKIN`, `SAT`, `MATCH` and more, as plain CDL values you can change. See [node trees](docs/node-trees.md).
- Checks every shot before you see it: clipped highlights, crushed shadows, out-of-gamut colour, exposure, noise and how close it sits to the rest of its scene. A shot that fails gets one automatic retry, then a flag.
- Studio grades on a new color version, "Benchtop Auto Color", so your original grade is one click away. Free gets one LUT per shot, an ASC CDL collection and a report with before and after frames.
- The rules are a plain file, [`rules.toml`](benchtop/color/rules.toml): add a camera or change a threshold without touching code. The roadmap is in the [Auto Color plan](docs/auto-color-plan.md).

## Studio and Free

| | Studio (live) | Free (timeline files) |
| --- | --- | --- |
| Silence cutter | New timeline, or markers on the cuts | Cut timeline to import |
| Filler words | Yes | Yes |
| VFX pull sheet, CSV, EDL | Yes | Yes |
| VFX plates | Rendered by Resolve | Cut from camera files by ffmpeg |
| Deliverables | Can render the master for you | From the master you rendered |
| Media doctor | Relinks the media pool | Relinked timeline to import |
| Auto Color | Grades a new color version, labeled nodes | Per-shot LUTs, CDLs and a QC report |

## FAQ

**Is it free?** Yes. The app is MIT licensed, with no account, no telemetry and nothing uploaded. Auto Color's trained Community Models, when they ship, are free for any footage work, paid jobs included, under the [Community Model License](MODEL_LICENSE.md).

**Why a separate window instead of a panel inside Resolve?** In-app script UIs (UIManager and Workflow Integrations) need Studio, and Free 21.1 has no Python scripting. A separate window works for both editions. It opens from Workspace › Scripts › Benchtop.

**Benchtop says it can't reach Resolve.** On Studio, set External scripting to Local (Preferences › System › General) and restart Resolve. On Free, use the timeline file round trip.

**Does Benchtop change my edit?** The silence cutter always builds a new timeline (or only adds markers). The media doctor relinks clips, which is the point. Nothing else writes to your project.

**Which versions?** Studio's live mode uses the Resolve 18.5+ scripting API. Free mode works with any Resolve that exports FCPXML or OTIO.

**Windows shows a SmartScreen warning.** New apps without a Windows code-signing certificate get one. Choose More info › Run anyway. Mac builds are signed and notarized.

## Run from source

```bash
git clone https://github.com/cinegach/benchtop && cd benchtop
pip install -e ".[window,dev]"      # add ,fillers for the filler engine
python -m benchtop --demo               # sample project, no Resolve needed
python -m benchtop                      # the real thing
pytest                              # needs ffmpeg on PATH
```

## Contributing

A new tool is one Python module and one panel. [CONTRIBUTING.md](CONTRIBUTING.md) walks through it, and demo mode means you don't need Resolve Studio to work on Benchtop. Issues labeled [good first issue](https://github.com/cinegach/benchtop/issues?q=is%3Aopen+label%3A%22good+first+issue%22) are scoped to an evening.

Auto Color's next step is a set of free Community Models trained on footage from the people who use it. [Add your camera](https://github.com/cinegach/benchtop/issues/new?template=camera.yml) or [contribute footage](https://github.com/cinegach/benchtop/issues/new?template=footage.yml); the [plan](docs/auto-color-plan.md) lists where ML engineers and colorists can help.

Every contributor gets credit here and free supporter builds for life. Issues labeled 💎 Bounty pay cash on merge.

### Contributors

<!-- ALL-CONTRIBUTORS-LIST:START - Do not remove or modify this section -->
<!-- ALL-CONTRIBUTORS-LIST:END -->

## Credits

Made by Steven Shulgach, DP and VFX supervisor at Cinegach Studios.

Built on [ffmpeg](https://ffmpeg.org), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [pywebview](https://pywebview.flowrl.com), and the [Outfit](https://github.com/Outfitio/Outfit-Fonts) and [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) typefaces. Licenses in [THIRD_PARTY.md](THIRD_PARTY.md).

DaVinci Resolve is a trademark of Blackmagic Design Pty Ltd. Benchtop is an independent project, not affiliated with or endorsed by Blackmagic Design.
