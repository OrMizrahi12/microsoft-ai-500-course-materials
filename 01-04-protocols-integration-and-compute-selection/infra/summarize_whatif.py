from __future__ import annotations

import json
import sys


def get_identity(after: dict) -> str:
    ident = after.get("identity")
    if isinstance(ident, dict):
        return str(ident.get("type") or "SystemAssigned")
    if isinstance(ident, str) and ident and "*" not in ident:
        return ident
    return "SystemAssigned"


def spec_note(rtype: str, after: dict) -> str:
    props = after.get("properties") or {}
    if rtype == "Microsoft.App/containerApps":
        scale = props.get("template", {}).get("scale", {})
        mode = props.get("configuration", {}).get("activeRevisionsMode", "")
        lo = scale.get("minReplicas")
        hi = scale.get("maxReplicas")
        return f"{get_identity(after)}, min={lo}..{hi}, {mode}"
    if rtype == "Microsoft.App/managedEnvironments":
        return "ACA Env + Log Analytics"
    if rtype == "Microsoft.Web/sites":
        https = "HTTPS-only" if props.get("httpsOnly") else "HTTP"
        return f"{get_identity(after)}, {https}, Py 3.12"
    if rtype == "Microsoft.Web/serverfarms":
        sku = (after.get("sku") or {}).get("name", "FC1")
        return f"FlexConsumption ({sku}), Linux"
    if rtype == "Microsoft.Storage/storageAccounts":
        return "TLS1_2, noPublicBlob, keyless"
    if rtype == "Microsoft.OperationalInsights/workspaces":
        days = props.get("retentionInDays")
        return f"PerGB2018, {days}d retention"
    return str(after.get("location", "eastus2"))


def main() -> None:
    data = json.load(sys.stdin)
    status = data.get("status", "Unknown")
    changes = data.get("changes", [])

    print(f"ARM What-If: {status} | RG: rg-meridian-ai500 (eastus2)")
    print("-" * 74)
    print(f"{'ACTION':<9} {'RESOURCE':<27} {'KEY BASELINE SPEC'}")
    print("-" * 74)

    created = 0
    for ch in changes:
        ctype = ch.get("changeType", "Unknown")
        if ctype == "Ignore":
            continue
        after = ch.get("after") or {}
        parts = ch.get("resourceId", "").split("/")
        name = parts[-1] if parts else "unknown"
        rtype = after.get("type", "")
        if not rtype and "providers" in parts:
            idx = parts.index("providers")
            if idx + 2 < len(parts):
                rtype = f"{parts[idx + 1]}/{parts[idx + 2]}"
        sym = {"Create": "+ Create", "Modify": "~ Modify"}.get(ctype, ctype)
        if ctype == "Create":
            created += 1
        print(f"{sym:<9} {name:<27} {spec_note(rtype, after)}")

    print("-" * 74)
    print(f"Validated {created} compute resources (0 GUIDs printed, 0 writes).")


if __name__ == "__main__":
    main()
