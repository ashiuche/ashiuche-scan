resource "aws_eks_cluster" "dev" {
  name     = "dev-platform"
  role_arn = var.cluster_role_arn
  version  = var.dev_version

  vpc_config {
    subnet_ids = var.subnet_ids
  }
}

module "eks_preview" {
  source             = "terraform-aws-modules/eks/aws"
  version            = "~> 21.0"
  name               = "preview"
  kubernetes_version = "1.34"
  vpc_id             = var.vpc_id
  subnet_ids         = var.subnet_ids
}

resource "aws_autoscaling_group" "dev_workers" {
  name                = "dev-workers"
  min_size            = 1
  max_size            = 3
  desired_capacity    = 2
  vpc_zone_identifier = var.subnet_ids

  launch_template {
    id      = var.launch_template_id
    version = "$Latest"
  }

  tag {
    key                 = "owner"
    value               = "platform"
    propagate_at_launch = true
  }
}

resource "aws_ebs_volume" "dev_build_cache" {
  availability_zone = "us-east-1a"
  size              = 500
  type              = "gp2"
  tags              = { owner = "platform", cost_center = "engineering" }
}
