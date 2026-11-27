"""Public calendar snapshot. Month-only AKS dates use the last calendar day."""
from decimal import Decimal

VERIFIED_ON = "2026-11-27"
EKS_SOURCE = "https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html"
AKS_SOURCE = "https://learn.microsoft.com/en-us/azure/aks/supported-kubernetes-versions"
EKS_PRICING = "https://aws.amazon.com/eks/pricing/"
AKS_PRICING = "https://azure.microsoft.com/en-us/pricing/details/kubernetes-service/"
EBS_PRICING = "https://aws.amazon.com/ebs/pricing/"
EKS = {
    "1.31": ("2025-11-26", "2026-11-26"),
    "1.32": ("2026-03-23", "2027-03-23"),
    "1.33": ("2026-07-29", "2027-07-29"),
    "1.34": ("2026-12-02", "2027-12-02"),
    "1.35": ("2027-03-27", "2028-03-27"),
    "1.36": ("2027-08-02", "2028-08-02"),
    "1.37": ("2027-12-01", "2028-12-01"),
}
AKS = {
    "1.30": ("2025-08-22", "2026-07-31"),
    "1.31": ("2025-11-01", "2026-11-30"),
    "1.32": ("2026-03-31", "2027-03-31"),
    "1.33": ("2026-07-31", "2027-07-31"),
    "1.34": ("2026-11-30", "2027-11-30"),
    "1.35": ("2027-03-31", "2028-03-31"),
    "1.36": ("2027-06-30", "2028-06-30"),
    "1.37": ("2027-10-31", "2028-10-31"),
}
STANDARD_HOURLY = Decimal("0.10")
EXTENDED_HOURLY = Decimal("0.60")
ANNUAL_SUPPORT_DELTA = int((EXTENDED_HOURLY - STANDARD_HOURLY) * 8760)
GP2_GIB_MONTH = Decimal("0.10")
GP3_GIB_MONTH = Decimal("0.08")
SCHEDULE_ACTIVE_HOURS = 55
WEEK_HOURS = 168
