# ashiuche-scan

Turn AWS and Azure Terraform into a pull request backlog for Kubernetes upgrades, non-production schedules, EBS volumes and cost-allocation tags. Findings include a file, line, suggested change and provider reference. The scanner runs locally with Python 3.9 or later, without cloud credentials, Terraform initialization or network access.

## Run the example

```sh
git clone https://github.com/ashiuche/ashiuche-scan.git
cd ashiuche-scan
./ashiuche-scan examples/sample-aws-azure --as-of 2026-11-27 --format md
```

Scan your own repository with `python3 -m ashiuche_scan scan /path/to/terraform`. Both a directory and an individual `.tf` file are accepted. Single-file scans also read sibling variable defaults.

| Option | Effect |
|---|---|
| `--format text\|md\|json\|sarif` | Default is text. Markdown fits a PR comment. SARIF 2.1.0 includes file locations for code scanning. |
| `--as-of YYYY-MM-DD` | Evaluate the embedded calendar on this date. Defaults to today in UTC. |
| `--warn-days N` | Include clusters within N days of the end of standard support. Defaults to 90. |
| `--fail-on none\|low\|medium\|high\|critical` | Return 1 for findings at or above the threshold. Defaults to none. |
| `--output FILE` | Write the report to a file. Defaults to standard output. |

Exit codes are 0 for a passing scan, 1 for a severity threshold met and 2 for an invalid invocation or path. Skipped files produce warnings on stderr and are identified in each report. JSON includes the scan date, summary, findings, skipped files and pricing assumptions.

## Use in GitHub Actions

```yaml
name: Terraform cost backlog
on: [pull_request]
permissions:
  contents: read
jobs:
  cost:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: ashiuche/ashiuche-scan@v0.1.0
        id: cost
        with:
          path: .
          format: md
          warn-days: '90'
          fail-on: none
          sarif-file: cost.sarif
          markdown-file: cost.md
      - name: Add the report to the job summary
        run: cat cost.md >> "$GITHUB_STEP_SUMMARY"
```

The action exposes `findings-count`, `estimated-annual-usd` and `report-path`. The report path points to the primary report on the runner. Uploading SARIF and posting PR comments are separate workflow steps under your control.

## Example report

The following is the output of the example command above.

## Cloud Cost & Kubernetes Support PR Backlog

2026-11-27 · 8 findings · $4,500/year priced
0 critical · 3 high · 3 medium · 2 low

| Priority | Location | Finding | USD/year | Recommended PR |
|---|---|---|---:|---|
| high [ASHI-AKS-001](https://learn.microsoft.com/en-us/azure/aks/supported-kubernetes-versions) | aks\_staging.tf:1 | AKS 1.34 community support ends in 3 days (2026-11-30). LTS requires Premium. Standard has no automatic surcharge. | — | Stage the next supported minor upgrade and test add-ons and node pools. |
| high [ASHI-EKS-001](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html) | eks\_dev.tf:1 | EKS 1.33 in extended support. $0.50/hour × 8,760 hours. | $4,380 | Stage the next supported minor upgrade and test add-ons and node pools. |
| high [ASHI-EKS-001](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html) | eks\_dev.tf:11 | EKS 1.34 standard support ends in 5 days (2026-12-02). Extended support would add $4,380/year. | — | Stage the next supported minor upgrade and test add-ons and node pools. |
| medium [ASHI-COMPUTE-001](https://learn.microsoft.com/en-us/azure/aks/start-stop-nodepools) | aks\_staging.tf:21 | No matching recurring scaling schedule found. | — | Test a 55-hour weekday schedule (~67% fewer active hours). |
| medium [ASHI-COMPUTE-001](https://docs.aws.amazon.com/autoscaling/ec2/userguide/ec2-auto-scaling-scheduled-scaling.html) | eks\_dev.tf:20 | No matching recurring scaling schedule found. | — | Test a 55-hour weekday schedule (~67% fewer active hours). |
| medium [ASHI-STORAGE-001](https://aws.amazon.com/ebs/pricing/) | eks\_dev.tf:39 | 500 GiB gp2 × $0.02/GiB-month × 12. | $120 | Check IOPS and throughput, then switch to gp3. |
| low [ASHI-TAGS-001](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/cost-alloc-tags.html) | eks\_dev.tf:1 | Missing declared tags: cost\_center, owner. | — | Add cost-allocation tags or verify inherited values. |
| low [ASHI-TAGS-001](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/cost-alloc-tags.html) | eks\_dev.tf:20 | Missing declared tags: cost\_center. | — | Add cost-allocation tags or verify inherited values. |

Annualized public list-price scenarios for declared resources. Actual billing depends on deployment, region, runtime, discounts and performance settings. Unpriced rows are excluded.

## What the estimates cover

| Rule | Interpretation |
|---|---|
| ASHI-EKS-001 | Standard EKS cluster support costs $0.10/hour. Extended support costs $0.60/hour. A cluster running for 8,760 hours at the higher rate has a $4,380 annualized premium. Only declarations already in that window enter the total. The fee starts at 00:00 UTC on the published end-of-standard-support date. [AWS calendar](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html) · [EKS pricing](https://aws.amazon.com/eks/pricing/) |
| ASHI-AKS-001 | Community support ending creates an upgrade decision. LTS requires Premium and explicit LTS enablement. At $0.60/hour for Premium versus $0.10/hour for Standard, upgrading tiers for LTS adds $4,380 per continuously running year. Standard keeps its own rate after community support ends. Unsupported versions can face platform-initiated upgrades on Microsoft's timetable. The conditional tier change is excluded from totals. [AKS calendar](https://learn.microsoft.com/en-us/azure/aks/supported-kubernetes-versions) · [AKS pricing](https://azure.microsoft.com/en-us/pricing/details/kubernetes-service/) |
| ASHI-COMPUTE-001 | A weekday development schedule of 55 active hours out of 168 removes 113 hours (67%). The dollar impact depends on node types, minimum capacity, commitments and actual usage. Review workload availability before scheduling. |
| ASHI-STORAGE-001 | A us-east-1 gp2-to-gp3 capacity comparison uses $0.10 versus $0.08 per GiB-month. Annual delta = $0.02 × size in GiB × 12. Extra IOPS and throughput can change the result. Non-production volumes of 200 GiB or more also get a sizing review. [EBS pricing](https://aws.amazon.com/ebs/pricing/) |
| ASHI-TAGS-001 | Inspect literal declarations for owner and cost_center, case-insensitively. Reconcile findings with provider default tags, policies and billing tag activation. |

Calendars checked on **2026-11-27**. For AKS entries published by month, the scanner uses the last day of that month as a planning date. Regional rollouts can differ. Update the embedded calendar when providers revise it.

## Static scan scope

The scanner reads resource and module declarations, literal attributes, nested blocks and direct variable references with scalar defaults in the same directory. It recognizes EKS modules by their source or module name. It ignores downloaded modules under `.terraform`, Git metadata and symlinked files. It does not execute expressions, inspect state, load overrides from tfvars or query billing. Dynamic values and unknown versions can leave a rule without enough evidence to report. A malformed file is skipped as a unit.

Non-production signals come from the scan directory name, relative file path, resource label or literal tag values. The schedule rule looks for a recurring AWS Auto Scaling schedule or recurring Azure autoscale profile that names the resource in the same Terraform module. External schedulers and policies require manual review.

Priced rows use declared resource counts when literal. Unresolved multiplicity is unpriced. Separate directories can represent alternatives, examples or environments. Choose a scan path that represents the deployment you intend to estimate. Compare the supported-version findings with the live control plane before proposing an upgrade.

[Guard pilot for cloud providers](https://ashiuche.com/guard/) · [Software roadmap](ROADMAP.md) · [Ashiuche](https://ashiuche.com/) · [MIT license](LICENSE)
