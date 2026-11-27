import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ScannerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)

    def write(self, name, body):
        path = self.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    def cli(self, *options, fmt="json", day="2026-11-27"):
        return subprocess.run(
            [sys.executable, "-B", "-m", "ashiuche_scan", "scan", str(self.path),
             "--as-of", day, "--format", fmt, *options], cwd=ROOT,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True, text=True)

    def report(self, **kwargs):
        result = self.cli(**kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def items(self, rule, **kwargs):
        return [row for row in self.report(**kwargs)["findings"] if row["rule_id"] == rule]

    def test_eks_dates_and_variable_scope(self):
        self.write("main.tf", 'resource "aws_eks_cluster" "blue" { version = var.release }')
        self.write("variables.tf", 'variable "release" { default = "1.34" }')
        self.write("other/variables.tf", 'variable "release" { default = "1.20" }')
        row, = self.items("ASHI-EKS-001")
        self.assertIn("5 days", row["finding"])
        self.assertIsNone(row["estimated_annual_usd"])
        row, = self.items("ASHI-EKS-001", day="2026-12-03")
        self.assertEqual(row["estimated_annual_usd"], 4380)

    def test_known_eks_module_and_old_versions(self):
        self.write("main.tf", 'module "k8s" {\n source = "terraform-aws-modules/eks/aws"\n kubernetes_version = "1.30"\n}\nmodule "unrelated" { kubernetes_version = "1.30" }')
        row, = self.items("ASHI-EKS-001")
        self.assertEqual(row["severity"], "critical")
        self.assertIsNone(row["estimated_annual_usd"])

    def test_aks_lts_conditional(self):
        self.write("aks.tf", 'resource "azurerm_kubernetes_cluster" "one" { kubernetes_version = "1.33.6" }')
        row, = self.items("ASHI-AKS-001")
        self.assertIn("Premium", row["finding"])
        self.assertIsNone(row["estimated_annual_usd"])

    def test_compute_schedule_matches_target(self):
        self.write("dev.tf", '''resource "aws_autoscaling_group" "a" {}
resource "aws_autoscaling_group" "b" {}
resource "aws_autoscaling_schedule" "night" {
  autoscaling_group_name = aws_autoscaling_group.a.name
  recurrence = "0 20 * * 1-5"
  desired_capacity = 0
}''')
        row, = self.items("ASHI-COMPUTE-001")
        self.assertEqual(row["resource"], "aws_autoscaling_group.b")
        self.assertIsNone(row["estimated_annual_usd"])

    def test_nested_storage_separate_sizes(self):
        self.write("dev.tf", '''resource "aws_instance" "worker" {
  root_block_device {
    volume_type = "gp2"
    volume_size = 500
  }
  ebs_block_device {
    volume_type = "gp3"
    volume_size = 200
  }
}''')
        rows = self.items("ASHI-STORAGE-001")
        self.assertCountEqual([row["estimated_annual_usd"] for row in rows], [120, None])
        self.assertCountEqual([row["line"] for row in rows], [2, 6])

    def test_tags_scope_and_expressions(self):
        self.write("main.tf", '''resource "aws_instance" "a" {
 tags = { Owner = "platform", cost_center = "ops" }
}
resource "aws_instance" "b" { tags = local.shared }
resource "aws_db_instance" "c" {
 description = "cost_center"
 tags = { owner = "ops" }
}''')
        row, = self.items("ASHI-TAGS-001")
        self.assertEqual(row["resource"], "aws_db_instance.c")
        self.assertIn("cost_center", row["finding"])

    def test_ignored_comments_heredocs_and_strings(self):
        self.write("main.tf", '''# resource "aws_instance" "fake" {}
/* { */ locals {
  note = <<-TEXT
  } resource "aws_instance" "fake" {
  TEXT
  punctuation = "//}#"
}
resource "aws_ebs_volume" "disk" {
  type = "gp2" // }
  size = 50
}''')
        row, = self.items("ASHI-STORAGE-001")
        self.assertEqual(row["estimated_annual_usd"], 12)
        self.assertEqual(row["line"], 8)

    def test_partial_empty_and_bad_file(self):
        self.write("empty.tf", "")
        self.write("ok.tf", 'resource "aws_instance" "a" {}')
        self.write("broken.tf", 'resource "aws_instance" "a" {\n tags = {')
        report = self.report()
        self.assertEqual([item["file"] for item in report["skipped_files"]], ["broken.tf"])
        self.assertEqual(len(report["findings"]), 1)

    def test_all_formats_and_exit_codes(self):
        self.write("main.tf", 'resource "aws_eks_cluster" "one" { version = "1.32" }')
        for fmt, expected in [("md", "|"), ("text", "$4,380"), ("json", '"summary"'), ("sarif", '"runs"')]:
            with self.subTest(fmt=fmt):
                result = self.cli(fmt=fmt)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(expected, result.stdout)
        sarif = self.report(fmt="sarif")
        self.assertEqual(sarif["version"], "2.1.0")
        run, = sarif["runs"]
        self.assertEqual(len(run["results"]), 2)
        self.assertIn("rules", run["tool"]["driver"])
        self.assertEqual(self.cli("--fail-on", "high").returncode, 1)
        self.assertEqual(self.cli("--fail-on", "critical").returncode, 0)
        self.assertEqual(self.cli("--warn-days", "-1").returncode, 2)
        self.assertEqual(self.cli(day="wrong").returncode, 2)

    def test_patterns_do_not_price_dynamic_expressions(self):
        self.write("main.tf", '''resource "aws_ebs_volume" "disk" {
 type = "gp2"
 size = 50 * var.count
}''')
        row, = self.items("ASHI-STORAGE-001")
        self.assertIsNone(row["estimated_annual_usd"])

    def test_eks_billing_starts_on_published_utc_date(self):
        self.write("main.tf", 'resource "aws_eks_cluster" "one" { version = "1.34" }')
        row, = self.items("ASHI-EKS-001", day="2026-12-02")
        self.assertEqual(row["estimated_annual_usd"], 4380)

    def test_isolated_action_entrypoint(self):
        result = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "ashiuche-scan"),
                                 str(self.path), "--format", "json"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["summary"]["findings_count"], 0)

    def test_cli_missing_path_and_output(self):
        absent = self.path / "not-found"
        command = [sys.executable, "-B", str(ROOT / "ashiuche-scan")]
        self.assertEqual(subprocess.run(command + [str(absent)], capture_output=True).returncode, 2)
        output = self.path / "findings.json"
        result = self.cli("--output", str(output))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(output.read_text())["findings"], [])

    def test_parser_valid_multiline_field_and_unquoted_labels(self):
        self.write("main.tf", '''resource "aws_ebs_volume" "data" {
 type = "gp2"
 size = (
   100 + 5
 )
 lifecycle {
   ignore_changes = [tags]
 }
}
variable region { default = "us-east-1" }''')
        row, = self.items("ASHI-STORAGE-001")
        self.assertIsNone(row["estimated_annual_usd"])

    def test_module_terraform_version_is_not_cluster_version(self):
        self.write("main.tf", '''module "eks" {
 source = "terraform-aws-modules/eks/aws"
 version = "1.31"
}''')
        self.assertFalse(self.items("ASHI-EKS-001"))

    def test_single_file_uses_sibling_defaults_only(self):
        self.write("cluster.tf", 'resource "aws_eks_cluster" "a" { version = var.release }')
        self.write("variables.tf", 'variable "release" { default = "1.33" }')
        self.write("other.tf", 'resource "aws_eks_cluster" "b" { version = "1.32" }')
        result = subprocess.run([sys.executable, "-B", str(ROOT / "ashiuche-scan"),
                                 str(self.path / "cluster.tf"), "--as-of", "2026-11-27",
                                 "--format", "json"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["summary"]["estimated_annual_usd"], 4380)

    def test_warn_days_and_extended_support_opt_out(self):
        self.write("main.tf", '''resource "aws_eks_cluster" "a" {
 version = "1.34"
 upgrade_policy { support_type = "STANDARD" }
}''')
        result = self.cli("--warn-days", "4")
        self.assertFalse(any(f["rule_id"] == "ASHI-EKS-001" for f in json.loads(result.stdout)["findings"]))
        row, = self.items("ASHI-EKS-001", day="2026-12-03")
        self.assertIsNone(row["estimated_annual_usd"])

    def test_tags_and_nonproduction_from_asg_tag_block(self):
        self.write("main.tf", '''resource "aws_autoscaling_group" "jobs" {
 tag {
   key = "environment"
   value = "sandbox"
 }
}''')
        row, = self.items("ASHI-COMPUTE-001")
        self.assertEqual(row["resource"], "aws_autoscaling_group.jobs")

    def test_invalid_iso_input(self):
        self.assertEqual(self.cli(day="20261127").returncode, 2)

    def test_aks_final_support_and_recent_minor(self):
        self.write("clusters.tf", '''resource "azurerm_kubernetes_cluster" "old" { kubernetes_version = "1.30" }
resource "azurerm_kubernetes_cluster" "stable" { kubernetes_version = "1.36" }''')
        row, = self.items("ASHI-AKS-001")
        self.assertEqual(row["severity"], "critical")
