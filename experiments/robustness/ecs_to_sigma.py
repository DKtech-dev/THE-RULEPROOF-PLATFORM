"""Map an AMIDES/ECS winlogbeat process-creation event to the flat Sigma field model.

AMIDES (Uetz et al., USENIX Security 2024, Distinguished Artifact) ships real attack
process-creation events in the Elastic Common Schema (ECS) shape produced by winlogbeat. The
field names there (``process.command_line`` etc.) differ from the Sysmon/Sigma field names that
SigmaHQ process-creation rules use (``CommandLine`` etc.). This mapping is the standard Sysmon
-> Sigma correspondence; it is the only adaptation applied to the AMIDES data, and it changes no
command-line or image *value*.
"""
from __future__ import annotations
import json

# ECS path -> Sigma process_creation field name.
_MAP = {
    "process.command_line": "CommandLine",
    "process.executable": "Image",
    "process.name": "_ProcName",
    "process.working_directory": "CurrentDirectory",
    "process.parent.command_line": "ParentCommandLine",
    "process.parent.executable": "ParentImage",
    "winlog.event_data.OriginalFileName": "OriginalFileName",
    "winlog.event_data.Company": "Company",
    "winlog.event_data.Description": "Description",
    "winlog.event_data.Product": "Product",
    "winlog.event_data.IntegrityLevel": "IntegrityLevel",
    "winlog.event_data.CurrentDirectory": "CurrentDirectory",
    "winlog.event_data.User": "User",
    "winlog.event_data.LogonId": "LogonId",
    "hash.md5": "md5",
    "hash.sha256": "sha256",
}


def _get(d, dotted):
    cur = d
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def map_event(ecs: dict) -> dict:
    out = {}
    for src, dst in _MAP.items():
        v = _get(ecs, src)
        if v is not None and not isinstance(v, (dict, list)):
            out[dst] = v
    # User as DOMAIN\name when available (Sigma rules compare the full principal)
    dom = _get(ecs, "user.domain")
    name = _get(ecs, "user.name")
    if "User" not in out and dom and name:
        out["User"] = f"{dom}\\{name}"
    return out


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return map_event(json.load(fh))
