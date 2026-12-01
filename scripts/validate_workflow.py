#!/usr/bin/env python3
"""Validate n8n workflow JSON syntax, node graph integrity, and fixture files."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_PATH = ROOT / "n8n-outbound-sub-domain-pool-auto-rotator-warm-standby.json"
POLICY_PATH = ROOT / "config" / "rotation-policy.json"
FIXTURES = [
    ROOT / "fixtures" / "sample-pool-degraded.json",
    ROOT / "fixtures" / "sample-pool-healthy.json",
]

def main() -> int:
    errors = []

    if not WORKFLOW_PATH.exists():
        errors.append(f"Missing workflow JSON: {WORKFLOW_PATH}")
    else:
        wf = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
        for key in ("name", "nodes", "connections", "settings"):
            if key not in wf:
                errors.append(f"Workflow missing top-level key '{key}'")
        node_names = {n.get("name") for n in wf.get("nodes", [])}
        node_ids = [n.get("id") for n in wf.get("nodes", [])]
        if len(node_ids) != len(set(node_ids)):
            errors.append("Duplicate node IDs detected")
        for src, targets in wf.get("connections", {}).items():
            if src not in node_names:
                errors.append(f"Connection source node not found: {src}")
            for channel_list in targets.get("main", []):
                for edge in channel_list:
                    dst = edge.get("node")
                    if dst not in node_names:
                        errors.append(f"Connection target node not found: {dst}")

    if POLICY_PATH.exists():
        json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    else:
        errors.append(f"Missing policy config: {POLICY_PATH}")

    for fx in FIXTURES:
        if fx.exists():
            data = json.loads(fx.read_text(encoding="utf-8"))
            if "domainPool" not in data or not isinstance(data["domainPool"], list):
                errors.append(f"Fixture missing 'domainPool' list: {fx.name}")
        else:
            errors.append(f"Missing fixture file: {fx}")

    if errors:
        for e in errors:
            print(f"[ERROR] {e}", file=sys.stderr)
        return 1

    print("[OK] Workflow JSON, rotation policy, and sample fixtures are valid.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
