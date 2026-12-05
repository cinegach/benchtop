# Contributing to Benchtop

Thanks for helping. You don't need Resolve Studio to work on Benchtop: demo mode runs every tool for real against a stand-in project on generated sample media.

## What you get

- **Credit.** Every merged PR, camera profile and footage contribution puts you in the README's contributors list and the release notes.
- **Supporter builds free for life.** Signed, auto-updating builds are the paid tier. Anyone with a merged PR or accepted footage gets them free, for good.
- **Bounties.** Issues labeled [💎 Bounty](https://github.com/cinegach/benchtop/issues?q=is%3Aopen+label%3A%22%F0%9F%92%8E+Bounty%22) pay cash when your PR is merged, through Algora. The amount is on the issue. Comment `/attempt` before you start so two people don't race the same one.

## Setup (five minutes)

```bash
git clone https://github.com/cinegach/benchtop && cd benchtop
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[window,dev]"
python -m benchtop --demo                                  # opens the hub on the sample project
pytest                                                 # needs ffmpeg on PATH
```

No ffmpeg? `brew install ffmpeg`, `winget install ffmpeg`, or `sudo apt install ffmpeg`.

The UI is plain HTML, CSS and JS in `benchtop/ui/` with no build step. Edit, reload the window.

## Adding a camera to Auto Color

Cameras live in `benchtop/color/rules.toml`, not in Python. Add a `[[camera]]` entry with its log curve, gamut and the words that identify it in file names or metadata, then add a line to `test_camera_detection` in `tests/test_color.py`. A new log curve also needs its formula in `benchtop/color/spaces.py` and its 18% grey value in the `GREY` table of the same test file.

Open a [camera issue](https://github.com/cinegach/benchtop/issues/new?template=camera.yml) first and link the manufacturer's curve document. A short clip from the camera, ideally with a color chart in frame, lets us check the math. Clips sent for testing are only used to test.

## Footage for the Community Models

Auto Color's learned models train on footage people choose to give. Read the [Footage Contribution Release](FOOTAGE_RELEASE.md), then open a [footage issue](https://github.com/cinegach/benchtop/issues/new?template=footage.yml); a maintainer replies with a private upload link. Your footage trains only the free Community Models under the [Community Model License](MODEL_LICENSE.md), never the maintainers' private models.

## How Benchtop is put together

```
benchtop/
  app.py              starts the server and the window
  server.py           local JSON API on 127.0.0.1 (token-protected)
  session.py          which Resolve we're talking to: studio | free | demo
  resolve_bridge.py   every Resolve API call lives here
  mock_resolve.py     stand-in for Resolve's API (tests and demo mode)
  timeline/           the timeline model, plus FCPXML, OTIO and EDL readers/writers
  color/              Auto Color: camera curves and gamuts, rulebook (rules.toml), balance, QC, LUT writers
  tools/              one module per tool
  ui/                 the hub: index.html, app.css, app.js, icons.js
```

Every tool works on the same `Timeline` model, whether it came from a live Resolve or an exported file. That's why one tool covers Studio and Free.

More detail in [docs/architecture.md](docs/architecture.md).

## Adding a tool

1. **Module.** Create `benchtop/tools/your_tool.py` with:

   ```python
   def run(session, action: str, params: dict, job) -> dict:
       tl = session.timeline(params)           # live or from a file, you don't care
       job.update(0.5, "Doing the thing")      # progress + message in the hub
       ...
       return {"wrote": out_path, "kind": "file"}
   ```

   `action` is `"analyze"` (preview, change nothing) or `"apply"`.

2. **Register it** in `benchtop/tools/__init__.py`.
3. **Panel.** Add an entry to `TOOLS` in `benchtop/ui/app.js` (`title`, `view()`, `params()`), and an icon to `benchtop/ui/icons.js`.
4. **Resolve calls** go in `resolve_bridge.py`, with a matching method in `mock_resolve.py`.
5. **Tests** in `tests/`. Use the `speech_clip` fixture for real media and `MockResolve` for Studio behavior.

## Before you open a PR

- `pytest` passes and `ruff check benchtop tests` is clean.
- UI change? Run `python scripts/screenshots.py` and include a screenshot in the PR.
- Keep copy short. Labels name the thing; no explanatory text under headings.
- One change per PR. Small PRs get merged fastest.

Every PR gets a reply. If you're unsure where to start, comment on an issue and ask.

## Reporting bugs

Use the bug template. The most useful details: Resolve version and edition, your OS, the Benchtop version (Settings › About), and what you expected.
