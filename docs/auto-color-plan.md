# Auto Color: plan

Status: AC-0 is built (`benchtop/color/`, `benchtop/tools/autocolor.py`) and passes its tests against a mock Resolve. It has not yet run against real Resolve Studio 21.2; see [To verify](#to-verify-in-resolve-212). Help wanted, see [Who we need](#who-we-need).

Auto Color reads each shot, picks the right color pipeline for the camera and the delivery, builds a labeled node tree in Resolve, and checks the result before you see it. It produces a correct, matched base grade and a QC report in minutes. A colorist finishes from there; Auto Color doesn't claim to replace one.

It runs in four stages, the same loop a colorist works in: look at the footage, decide, grade, check.

```
Perceive ──► Decide ──► Build ──► Check ──┐
   ▲                                      │
   └───────────── fix or flag ◄───────────┘
```

## 1 Perceive

No machine learning. Benchtop already reads media with ffprobe; this stage adds measurements.

| Reads | From |
| --- | --- |
| Camera, codec, bit depth, chroma subsampling, gamma and gamut tags, frame rate | ffprobe, Resolve clip properties |
| ISO, white balance, shutter where the camera writes them | Clip metadata |
| Exposure histogram, clipped highlights %, black floor, highlight roll-off | 8–16 sampled frames per shot |
| Noise level | Variance in flat patches, per channel |
| White balance cast | Robust gray-world plus near-neutral pixel estimate |
| Shot similarity | Color statistics, used to group shots of one scene |

Output: one shot profile (JSON) per clip, shown in the panel so you can see what it detected and correct it.

## 2 Decide

A rulebook, `benchtop/color/rules.toml`, so colorists can extend it without touching Python. Your own `rules.toml` in Benchtop's data folder overrides it and survives updates:

| Decision | Rule source |
| --- | --- |
| Input transform | Camera and log curve table (S-Log3, LogC3/4, V-Log, C-Log2/3, BMD Film Gen 5, N-Log, F-Log2, DJI D-Log, Apple Log, RED Log3G10) |
| Working space | DaVinci Wide Gamut / Intermediate by default; ACEScct when the project is ACES |
| Output transform | The delivery target from the Deliverables pack: Rec.709 Gamma 2.4, Rec.709-A, sRGB, Rec.2100 HLG/PQ |
| Noise reduction | Thresholds on measured noise, bit depth, codec and ISO. Studio only (Resolve Free has no NR); Free gets a warning in the report |
| Look | A template you pick, or a reference still you supply (see Model B) |

An optional text brief ("moody night thriller, cool shadows, warm skin") can pick the template and its strength through an LLM. Off by default; Auto Color works without it.

## 3 Build: one node tree, every node labeled

Resolve's scripting API can read node labels but can't set them. So the labels live in templates: each look is a still (`.drx`) built once in Resolve with every node named. Benchtop applies it with `Graph.ApplyGradeFromDRX`, then writes the per-shot values into fixed nodes with `TimelineItem.SetCDL` and `Graph.SetLUT`. Node numbers never change between looks, so node 03 always means balance.

| Node | Label | Set by |
| --- | --- | --- |
| 01 | `NR` | Template variant: off, light, medium (Studio) |
| 02 | `INPUT CST` | Resolve color management per clip, or a per-camera template variant |
| 03 | `BALANCE` | CDL: white balance and exposure |
| 04 | `CONTRAST` | CDL: contrast and black level |
| 05 | `MATCH` | CDL: shot-to-shot match within a scene |
| 06 | `SKIN` | Empty, kept for the colorist |
| 07 | `LOOK` | Per-shot `.cube` from the look engine |
| 08 | `COLORIST` | Empty, yours |
| 09 | `OUTPUT CST` | Template, from the delivery target |

Everything stays editable: CDL values sit in the primaries, the look is a LUT on its own node you can dial back with key output gain, and nothing is baked.

**Studio:** applied live, on a new color version of each clip named "Benchtop Auto Color", so the original grade stays on Version 1. Without the template installed, each shot gets one LUT on node 01 that carries the whole chain.

**Free:** no scripting, so Benchtop writes a folder per timeline: one `.cube` per shot (input, grade and output in one), each shot's grade alone as a working-space LUT, the input and output LUTs, an ASC CDL collection (`.ccc`), an EDL carrying the CDLs as `*ASC_SOP` comments, the templates if installed, the QC report and a step-by-step sheet.

### Making the template

The API can't label nodes, so the labeled tree comes from a still made once in Resolve Studio:

1. On any clip, build nine serial nodes and label them, in order: `NR`, `INPUT CST`, `BALANCE`, `CONTRAST`, `MATCH`, `SKIN`, `LOOK`, `COLORIST`, `OUTPUT CST`. Leave them empty.
2. Grab a still, right-click it in the Gallery, **Export**, and save it as `Benchtop AC0.drx`.
3. For the noise variants, set Temporal and Spatial NR on node 01 (light, then medium), and export `Benchtop AC0 NR Light.drx` and `Benchtop AC0 NR Medium.drx`.
4. Put the files in `benchtop/color/templates/` (to ship them) or in Benchtop's data folder under `autocolor/templates/` (just for you).

Benchtop reads the labels back after applying the still, so the node order can change as long as the labels stay.

## 4 Check

Benchtop computed every value, so it can render the grade onto the sampled frames itself (ffmpeg `lut3d` plus the CDL math) and measure:

| Check | Fails when |
| --- | --- |
| Clipped highlights | More of the frame clips than the source did |
| Crushed blacks | Shadow detail lost against the source |
| Legal range | Outside the delivery's legal levels |
| Gamut | Out-of-gamut pixels for the output space |
| Scene match | ΔE2000 between matched shots above threshold |
| Skin | Skin hue off the skin-tone line (after skin detection lands) |
| Noise | Measured noise above threshold and NR not applied |

A failing shot gets one automatic retry with adjusted values, then a flag in the report. The report sits in the Benchtop panel like the Media doctor's and exports as CSV and HTML.

## Where machine learning comes in

The pipeline ships first with classical math (v0). Models replace parts of it once they beat v0 in blind tests.

| Part | Approach | Data |
| --- | --- | --- |
| v0 balance | Robust gray-world, near-neutral detection, exposure to target | None |
| Model A, balance | Small CNN that predicts a per-shot 3D LUT from a downsampled frame. Under 1M parameters, runs on CPU in Benchtop, no GPU for users | Clean graded frames with random known damage applied (white balance, tint, exposure, saturation, wrong log curve). The model learns to undo it, so the right answer is always known exactly |
| Model B, look and reference match | A reference still or template in, a LUT out | Before/after pairs from graded projects |
| Train on your own grades | Tooling to fine-tune A and B on your past Resolve projects, locally or on a rented GPU | Your projects. Resolve exports a shot's grade as a LUT, which is exact ground truth for global grades |

Prior art we build on or measure against:

- [LumiVideo](https://eurekaarrow.github.io/LumiVideo/) (2026): the four-stage agent design this plan follows, outputting CDL and LUT parameters for Resolve.
- [Video Color Grading via LUT Generation](https://github.com/seunghyuns98/VideoColorGrading) (ICCV 2025, Apache-2.0): reference design for Model B. Its released weights were trained on clips from commercial films, so Benchtop won't ship them.
- [Image-Adaptive 3D LUT](https://github.com/HuiZeng/Image-Adaptive-3DLUT), [SepLUT](https://github.com/ImCharlesY/SepLUT), [NILUT](https://github.com/mv-lab/nilut): LUT-predicting models for Model A. The Image-Adaptive 3D LUT authors list a PCT patent; we check its status before using that design.
- [OpenColorIO](https://opencolorio.org), [ACES](https://github.com/ampas/aces-dev), [OpenDRT](https://github.com/jedypod/open-display-transform): color management.

## Data rules

Two kinds of model, kept apart:

- **Community Models** train on contributor footage plus CC0 and CC-BY sources. They're published under the [BenchTOP Community Model License](../MODEL_LICENSE.md): free for any footage work, no reselling, and organizations over US $1M in revenue need written permission.
- **Private models** train only on footage and grades the maintainers own. Contributor footage never goes into them.

Training data is only data we have the rights to use:

- Contributor footage under the [Footage Contribution Release](../FOOTAGE_RELEASE.md), which covers ownership, people on camera and client approval.
- CC0 and CC-BY sources, with attribution.
- For private models, footage and grades the maintainers own.

Not used: MIT-Adobe FiveK (research-only license) or any dataset cut from commercial films. Every source is logged with its license in [DATASETS.md](../DATASETS.md) before it's used.

## Compute

Users need no GPU; inference runs on CPU. Training runs on rented GPUs (L40S class is enough for these model sizes). Expected budget for Model A: roughly 25–50 GPU-hours across iterations. No GPU time is spent until v0 ships and the dataset is assembled.

## Milestones

| | Ships | ML |
| --- | --- | --- |
| AC-0 | Perceive, rulebook, labeled templates, v0 balance, QC report. **Built.** | No |
| AC-1 | Model A replaces v0 balance when it wins the blind test | Yes |
| AC-2 | Look templates library, reference-still match (Model B) | Yes |
| AC-3 | Train on your own grades | Yes |
| AC-4 | Optional text brief and an automatic critic loop | LLM |

How a milestone counts as done: on held-out projects, lower ΔE2000 to the real grade than Resolve's Auto Color, and preferred by colorists in a blind A/B.

## To verify in Resolve 21.2

- `AddVersion` and `LoadVersionByName` on timeline items, and that `ApplyGradeFromDRX` on the new version keeps the node labels for `GetNodeLabel` to read.
- `SetCDL` and `SetLUT` land on the expected nodes after that, with absolute LUT paths (Benchtop calls `RefreshLUTList` afterwards).
- Video versus full levels: Benchtop reads frames as Resolve shows them with data levels on Auto. Each log curve's 18% grey should land where the camera maker says once it's through Benchtop's input LUT; check against Resolve's own CST on a grey card.
- Color-managed projects: Benchtop leaves input and output to Resolve and only writes the CDLs. Confirm the working space it assumes matches the timeline color space.
- Free: importing `.drx` stills into the Gallery and applying them.

## Who we need

- **ML:** PyTorch, LUT-predicting models, dataset tooling.
- **Colorists:** rulebook entries, look templates, blind A/B testing.
- **Camera owners:** test clips from log profiles not covered yet.

Start in the [Auto Color issue](https://github.com/cinegach/benchtop/issues?q=label%3Aauto-color).
