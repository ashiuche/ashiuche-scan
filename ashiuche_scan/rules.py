"""Five static checks on declared resources and literal Terraform defaults."""
import re
from datetime import date
from pathlib import PurePath

from . import calendars as cal
from .hcl import object_entries, read_tree, scalar

SEVERITIES = ("critical", "high", "medium", "low")
TAGGABLE = {
    "aws_eks_cluster", "aws_autoscaling_group", "aws_ebs_volume", "aws_instance",
    "aws_db_instance", "azurerm_kubernetes_cluster", "azurerm_managed_disk",
    "azurerm_storage_account",
}
COMPUTE = {"aws_autoscaling_group", "aws_eks_node_group", "azurerm_kubernetes_cluster_node_pool"}
NONPROD = re.compile(r"(?:^|[^a-z0-9])(dev|stage|staging|sandbox|qa|test|nonprod)(?:$|[^a-z0-9])", re.I)
AWS_TAGS = "https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/cost-alloc-tags.html"
AZ_TAGS = "https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/tag-resources"
AWS_SCHEDULE = "https://docs.aws.amazon.com/autoscaling/ec2/userguide/ec2-auto-scaling-scheduled-scaling.html"
AZ_SCHEDULE = "https://learn.microsoft.com/en-us/azure/aks/start-stop-nodepools"
DISCLAIMER = ("Annualized public list-price scenarios for declared resources. Actual billing depends on "
              "deployment, region, runtime, discounts and performance settings. Unpriced rows are excluded.")


def support(provider, version, today, window, standard_only=False):
    if not isinstance(version, str) or not re.fullmatch(r"1\.\d{1,2}(?:\.\d+)?", version):
        return
    minor = ".".join(version.split(".")[:2])
    aws = provider == "EKS"
    table = cal.EKS if aws else cal.AKS
    source = cal.EKS_SOURCE if aws else cal.AKS_SOURCE
    rule = f"ASHI-{provider}-001"
    change = "Stage the next supported minor upgrade and test add-ons and node pools."
    dates = table.get(minor)
    if not dates:
        # Earlier minors had expired by the oldest final deadline in this snapshot.
        if int(minor.split(".")[1]) >= int(min(table).split(".")[1]) or today < date.fromisoformat(min(table.values())[1]):
            return
        return rule, "critical", f"{provider} {minor} is past its final support window.", None, change, source
    standard, final = map(date.fromisoformat, dates)
    remaining = (standard - today).days
    if today > final:
        return rule, "critical", f"{provider} {minor} passed its final support date ({final}).", None, change, source
    if remaining > window:
        return
    if aws and remaining <= 0:
        if standard_only:
            return rule, "high", f"EKS {minor} is past standard support with extended support disabled. Check the live version.", None, change, source
        return rule, "high", f"EKS {minor} in extended support. $0.50/hour × 8,760 hours.", cal.ANNUAL_SUPPORT_DELTA, change, source
    timing = f"ends in {remaining} days" if remaining >= 0 else "ended"
    message = f"{provider} {minor} {'standard' if aws else 'community'} support {timing} ({standard})."
    if aws:
        message += " Extended support would add $4,380/year." if not standard_only else " Extended support is disabled."
    else:
        message += " LTS requires Premium. Standard has no automatic surcharge."
    return rule, "high", message, None, change, source


def literal_tags(block, defaults):
    tags = {}
    if "tags" in block.attrs:
        entries = object_entries(block.attrs["tags"])
        if entries is None:
            return None
        tags.update({k.lower(): scalar(v, defaults) for k, v in entries.items()})
    for child in block.blocks:
        if child.kind == "dynamic" and child.labels == ("tag",):
            return None
        if child.kind == "tag":
            name = scalar(child.attrs.get("key", []), defaults)
            if not isinstance(name, str):
                return None
            tags[name.lower()] = scalar(child.attrs.get("value", []), defaults)
    return tags


def scheduled(block, kind, schedules, defaults):
    name_attr = {"aws_autoscaling_group": "name", "aws_eks_node_group": "node_group_name",
                 "azurerm_kubernetes_cluster_node_pool": "name"}[kind]
    name = scalar(block.attrs.get(name_attr, []), defaults)
    for schedule in schedules:
        if PurePath(schedule.file).parent != PurePath(block.file).parent:
            continue
        family = schedule.labels[0]
        target_key = {"aws_autoscaling_schedule": "autoscaling_group_name",
                      "azurerm_monitor_autoscale_setting": "target_resource_id"}[family]
        if family == "aws_autoscaling_schedule":
            if kind.startswith("azurerm") or not schedule.attrs.get("recurrence"):
                continue
        elif not kind.startswith("azurerm") or not any(
                child.kind == "profile" and any(b.kind == "recurrence" for b in child.blocks)
                for child in schedule.blocks):
            continue
        expression = schedule.attrs.get(target_key, [])
        if family == "aws_autoscaling_schedule" and kind == "aws_autoscaling_group" and name and scalar(expression, defaults) == name:
            return True
        ref = "".join(token.value for token in expression)
        if ref.startswith(block.address + "."):
            return True
    return False


def evaluate(block, defaults, schedules, today, window, base_name):
    kind = block.labels[0] if block.kind == "resource" else "module"
    tags = literal_tags(block, defaults)
    evidence = [base_name, block.file, block.labels[-1]]
    evidence.extend(str(v) for v in (tags or {}).values() if v is not None)
    nonprod = any(NONPROD.search(value) for value in evidence)

    def attr(name):
        return scalar(block.attrs.get(name, []), defaults)

    source = attr("source")
    eks_module = kind == "module" and (
        re.search(r"(?:^|[/_.-])eks(?:$|[/_.-])", str(source or block.labels[0]), re.I)
        and not (source and "//modules/" in source))
    if kind in ("aws_eks_cluster", "azurerm_kubernetes_cluster") or eks_module:
        aks = kind == "azurerm_kubernetes_cluster"
        version = attr("kubernetes_version") if aks else attr("version")
        if eks_module:
            version = attr("cluster_version") or attr("kubernetes_version")
        standard_only = any(b.kind == "upgrade_policy" and scalar(b.attrs.get("support_type", []), defaults) == "STANDARD"
                            for b in block.blocks)
        row = support("AKS" if aks else "EKS", version, today, window, standard_only)
        if row:
            yield block.line, row

    if kind in COMPUTE and nonprod and not scheduled(block, kind, schedules, defaults):
        idle = round(100 * (1 - cal.SCHEDULE_ACTIVE_HOURS / cal.WEEK_HOURS))
        yield block.line, ("ASHI-COMPUTE-001", "medium", "No matching recurring scaling schedule found.", None,
                           f"Test a 55-hour weekday schedule (~{idle}% fewer active hours).",
                           AZ_SCHEDULE if kind.startswith("azurerm") else AWS_SCHEDULE)

    devices = [b for b in block.blocks if kind in ("aws_instance", "aws_launch_configuration")
               and b.kind in ("root_block_device", "ebs_block_device")]
    if kind == "aws_ebs_volume":
        devices.append(block)
    for disk in devices:
        bare = disk is block
        size = scalar(disk.attrs.get("size" if bare else "volume_size", []), defaults)
        disk_type = scalar(disk.attrs.get("type" if bare else "volume_type", []), defaults)
        if disk_type == "gp2":
            price = None
            detail = "gp2 volume."
            if isinstance(size, int) and size > 0:
                price = float((cal.GP2_GIB_MONTH - cal.GP3_GIB_MONTH) * size * 12)
                detail = f"{size} GiB gp2 × $0.02/GiB-month × 12."
            yield disk.line, ("ASHI-STORAGE-001", "medium", detail, price,
                              "Check IOPS and throughput, then switch to gp3.", cal.EBS_PRICING)
        elif nonprod and isinstance(size, int) and size >= 200:
            yield disk.line, ("ASHI-STORAGE-001", "low", f"{size} GiB non-production volume.", None,
                              "Measure peak usage before sizing a replacement volume.", cal.EBS_PRICING)
    if kind in TAGGABLE and tags is not None:
        missing = sorted({"owner", "cost_center"} - tags.keys())
        if missing:
            yield block.line, ("ASHI-TAGS-001", "low", f"Missing declared tags: {', '.join(missing)}.", None,
                               "Add cost-allocation tags or verify inherited values.",
                               AZ_TAGS if kind.startswith("azurerm") else AWS_TAGS)


def scan(path, today, window):
    blocks, skipped = read_tree(path)
    defaults, schedules = {}, []
    for block in blocks:
        parent = PurePath(block.file).parent
        if block.kind == "variable":
            defaults.setdefault(parent, {})[block.labels[0]] = scalar(block.attrs.get("default", []))
        if block.kind == "resource" and block.labels[0] in ("aws_autoscaling_schedule", "azurerm_monitor_autoscale_setting"):
            schedules.append(block)
    findings = []
    base_name = (path if path.is_dir() else path.parent).resolve().name
    for block in blocks:
        if block.kind == "variable":
            continue
        local = defaults.get(PurePath(block.file).parent, {})
        count = scalar(block.attrs.get("count", []), local)
        if count == 0:
            continue
        for line, row in evaluate(block, local, schedules, today, window, base_name):
            rule, severity, message, price, change, url = row
            if price is not None and ("for_each" in block.attrs or ("count" in block.attrs and count is None)):
                price = None
            elif price is not None and isinstance(count, int):
                price *= count
            findings.append(dict(rule_id=rule, severity=severity, file=block.file, line=line,
                                 resource=block.address, finding=message, estimated_annual_usd=price,
                                 recommended_pr_change=change, source_url=url))
    findings.sort(key=lambda r: (SEVERITIES.index(r["severity"]), r["file"], r["line"], r["rule_id"]))
    summary = dict(findings_count=len(findings), severity_counts={s: sum(f["severity"] == s for f in findings)
                   for s in SEVERITIES}, estimated_annual_usd=round(sum(f["estimated_annual_usd"] or 0 for f in findings), 2))
    return dict(scan_date=today.isoformat(), summary=summary, findings=findings, skipped_files=skipped,
                pricing_disclaimer=DISCLAIMER)
