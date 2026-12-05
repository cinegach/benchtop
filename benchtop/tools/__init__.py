"""The tools Benchtop ships. Adding one: a module with run(session, action, params, job) -> dict,
an entry here, and a panel in benchtop/ui/app.js. See CONTRIBUTING.md."""
from __future__ import annotations

from . import autocolor, deliver, doctor, silence, vfx_pull

TOOLS = {
    "silence": {"module": silence, "title": "Silence Cutter", "actions": ["analyze", "apply"]},
    "vfx": {"module": vfx_pull, "title": "Shot Puller", "actions": ["analyze", "apply"]},
    "deliver": {"module": deliver, "title": "Deliverables", "actions": ["analyze", "apply"]},
    "doctor": {"module": doctor, "title": "Media Doctor", "actions": ["scan", "apply"]},
    "color": {"module": autocolor, "title": "Auto Color", "actions": ["analyze", "apply"]},
}


def run(name: str, session, action: str, params: dict, job) -> dict:
    tool = TOOLS.get(name)
    if not tool:
        raise ValueError(f"No tool called {name}")
    if action not in tool["actions"]:
        raise ValueError(f"{tool['title']} can't {action}")
    return tool["module"].run(session, action, params or {}, job)


def meta() -> dict:
    return {
        "silence": {"presets": silence.PRESETS, "defaults": silence.DEFAULTS},
        "vfx": {"defaults": vfx_pull.DEFAULTS},
        "deliver": {"presets": deliver.PRESETS, "defaults": deliver.DEFAULTS},
        "doctor": {"defaults": doctor.DEFAULTS, "searchFolders": doctor.default_search_folders()},
        "color": {"defaults": autocolor.DEFAULTS, "cameras": autocolor.cameras()},
    }
