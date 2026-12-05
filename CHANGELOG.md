# Changelog

## Unreleased

- Auto Color in Resolve Studio: LUTs are now written to Resolve's own LUT folder and the list is refreshed before they're set, because Resolve silently refuses LUTs anywhere else. Each grade is read back, and shots Resolve refused are reported instead of counted as graded. Found in the first test on Resolve Studio 21.
- Auto Color shot cards: drag across a frame to wipe between the camera log as shot and the grade, clear exposure, balance and contrast readouts, short camera names, shot and scene labels. Demo project uses photographic sample footage.
- Auto Color exposes low key shots for the key-lit subject instead of the frame average, so moody interviews keep their shadows. The gamut check now compares against the source.
- Contributing: credit and free supporter builds for every contributor, cash bounties on labeled issues, camera and footage issue forms, the BenchTOP Community Model License for Auto Color's future trained models, and the Footage Contribution Release.
- New brand: BenchTOP wordmark, drafted-b app icon for macOS, Windows and the browser tab, a new in-app logo, banner, social preview and screenshots. Source SVGs are in `docs/brand`.
- Auto Color (AC-0): reads each shot's camera and log curve, balances exposure and white balance, sets a gentle contrast, matches shots within a scene, and checks clipping, crushed blacks, gamut, exposure, noise and scene match before you see it. Studio grades on a new color version with labeled nodes (or one LUT per shot until the template is installed). Free gets per-shot LUTs, an ASC CDL collection and a QC report. Rulebook in `benchtop/color/rules.toml`.
- Cameras: Sony S-Log3, ARRI LogC3 and LogC4, Panasonic V-Log, Canon Log 3, Blackmagic Film Gen 5, RED Log3G10, Apple Log, DJI D-Log, Fujifilm F-Log2, Nikon N-Log, Rec.709.
- Demo project now uses generated S-Log3 and D-Log footage.

## 0.1.0

First public release.

- Silence and filler cutter: presets, auto threshold, waveform preview, new timeline or markers (Studio), FCPXML round trip (Free), optional on-device filler-word engine.
- VFX pull list: shots from markers, clip color, or track; handles; shot codes; CSV, EDL, pull sheet with thumbnails; ProRes 4444 or EXR plates.
- Deliverables pack: ten formats, blur-fill / crop / fit reframing, one naming pattern, optional −14 LUFS, Studio master render.
- Media doctor: offline scan, disconnected-drive detection, folder search with path-aware matching, relink (Studio) or relinked timeline (Free).
- Hub app for macOS, Windows, Linux; Workspace › Scripts menu entry; demo mode.
