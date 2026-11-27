import html
import json
import re
from urllib.parse import quote


def usd(amount):
    if amount is None:
        return "—"
    return f"\u0024{amount:,.2f}".removesuffix(".00")


def cell(value):
    return re.sub(r"([\\|\x60*_\[\]@])", r"\\\1", html.escape(str(value))).replace("\n", " ")


def sarif(report, prefix):
    rules = {}
    results = []
    for row in report["findings"]:
        rule = row["rule_id"]
        rules.setdefault(rule, {"id": rule, "name": rule.replace("-", ""), "helpUri": row["source_url"]})
        results.append({
            "ruleId": rule, "level": {"critical": "error", "high": "warning", "medium": "warning", "low": "note"}[row["severity"]],
            "message": {"text": f"{row['resource']} — {row['finding']} {row['recommended_pr_change']}"},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": quote(prefix + row["file"])},
                                                "region": {"startLine": row["line"]}}}],
            "properties": {"estimatedAnnualUsd": row["estimated_annual_usd"], "severity": row["severity"]},
        })
    notices = [{"level": "warning", "message": {"text": f"{entry['file']}: {entry['reason']}"}}
               for entry in report["skipped_files"]]
    run = {"tool": {"driver": {"name": "ashiuche-scan", "semanticVersion": "0.1.0", "rules": list(rules.values())}},
           "invocations": [{"executionSuccessful": True, "toolExecutionNotifications": notices}], "results": results}
    return {"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0", "runs": [run]}


def format_report(report, fmt, prefix=""):
    if fmt in {"json", "sarif"}:
        return json.dumps(report if fmt == "json" else sarif(report, prefix), indent=2, ensure_ascii=False) + "\n"
    md = fmt == "md"
    summary = report["summary"]
    lines = [("## " if md else "") + "Cloud Cost & Kubernetes Support PR Backlog",
             "", f"{report['scan_date']} · {summary['findings_count']} findings · {usd(summary['estimated_annual_usd'])}/year priced",
             " · ".join(f"{v} {s}" for s, v in summary["severity_counts"].items()), ""]
    if md:
        lines.extend(["| Priority | Location | Finding | USD/year | Recommended PR |",
                      "|---|---|---|---:|---|"])
    for row in report["findings"]:
        location = f"{row['file']}:{row['line']}"
        amount = usd(row["estimated_annual_usd"])
        if md:
            priority = f"{row['severity']} [{row['rule_id']}]({row['source_url']})"
            lines.append(f"| {priority} | {cell(location)} | {cell(row['finding'])} | {amount} | {cell(row['recommended_pr_change'])} |")
        else:
            lines.extend([f"{row['severity'].upper()} {row['rule_id']}  {location}  {row['resource']}  {amount}",
                          f"  {row['finding']} {row['recommended_pr_change']}"])
    for entry in report["skipped_files"]:
        warning = f"Skipped {entry['file']}: {entry['reason']}"
        lines.append(cell(warning) if md else warning)
    lines.extend(["", report["pricing_disclaimer"]])
    return "\n".join(lines) + "\n"
