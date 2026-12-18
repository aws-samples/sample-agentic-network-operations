#!/usr/bin/env python3
"""
Teardown script for the Agentic Network Operations sample.

Deletes every AWS resource that the deployment steps in README.md create, for ONE
environment in ONE region:

  1. Neptune Analytics      the graph (deletion protection is switched off first,
                            no snapshot is taken)
  2. SAM stack              Lambdas, Aurora workforce DB, secret, VPC, Cognito, the
                            AgentCore runtimes, Gateway and targets, and all IAM roles
  3. Retained resources     the two S3 buckets (all versions, including the packaged
                            runtime code), the KMS key (7 day deletion window, the
                            minimum), and the Lambda and AgentCore runtime log groups

Resources that other deployments in the same account may share are NOT deleted,
such as the SAM managed artifact stack (aws-sam-cli-managed-default).

Deployments made before the sample moved its AgentCore resources into the SAM
template used the AgentCore starter toolkit deploy scripts. Pass --legacy-toolkit to
also remove what those scripts created (runtimes, Gateway, Cognito user pool, ECR
repositories, CodeBuild projects and their IAM roles).

The script is idempotent: run it again if a step fails or times out. Always
start with --dry-run.

USAGE:
    python teardown.py --region us-east-2 --dry-run
    python teardown.py --region us-east-2
    python teardown.py --region us-east-2 --graph-id g-abc123 --stack-name my-stack

The region defaults to AWS_REGION, then to the environment default (test:
us-east-1, prod: us-west-2). The graph defaults to NEPTUNE_GRAPH_ID, then to a
graph named nw-england-electricity-network or
nw-england-electricity-distribution-network.

Prod: the SAM template retains the prod database, protects it from deletion and
keeps the KMS key. --env prod therefore also needs --force.

Required permissions: broad (IAM, S3, CloudFormation, Neptune Analytics,
AgentCore, Cognito, KMS, RDS, Logs). Run it with the credentials you deployed with.
"""

import argparse
import logging
import os
import re
import sys
import time
from typing import Callable, List, Optional, Set

import boto3
from botocore.exceptions import ClientError

DEFAULT_REGIONS = {"test": "us-east-1", "prod": "us-west-2"}
DEFAULT_STACK_NAME = "nw-england-network"
GRAPH_NAMES = (
    "nw-england-electricity-network",
    "nw-england-electricity-distribution-network",
)
LEGACY_SHARED_GATEWAY_ROLE = "AgentCoreGatewayExecutionRole"

# Error codes that mean the resource is already gone.
MISSING_CODES = {
    "ResourceNotFoundException",
    "ResourceNotFound",
    "NotFoundException",
    "NotFound",
    "NoSuchEntity",
    "NoSuchBucket",
    "RepositoryNotFoundException",
    "InvalidParameterException_NotFound",
}

log = logging.getLogger("teardown")


class Teardown:
    def __init__(self, args: argparse.Namespace):
        self.env: str = args.env
        self.region: str = args.region
        self.stack_name: str = args.stack_name
        self.graph_id: Optional[str] = args.graph_id
        self.dry_run: bool = args.dry_run
        self.force: bool = args.force
        self.delete_shared_role: bool = args.delete_shared_gateway_role

        self.session = boto3.Session(region_name=self.region)
        self.account_id = self.session.client("sts").get_caller_identity()["Account"]
        self.iam = self.session.client("iam")
        self.failures: List[str] = []

        self.legacy_toolkit: bool = args.legacy_toolkit
        # Runtime names created by the SAM template.
        self.stack_runtime_names = [f"netops_agent_{self.env}", f"netops_neptune_mcp_{self.env}"]
        # Runtime and Gateway names created by the earlier starter toolkit deploy scripts.
        self.agent_names = [
            f"network_operations_agent_{self.env}",
            f"neptune_mcp_runtime_{self.env}",
        ]
        self.gateway_name = f"netops-gateway-{self.env}"

    # ------------------------------------------------------------------ helpers
    def client(self, service: str):
        return self.session.client(service, region_name=self.region)

    def run(self, description: str, action: Callable[[], None]) -> bool:
        """Run one deletion. Missing resources count as success; other errors are recorded."""
        if self.dry_run:
            log.info("[dry-run] would %s", description)
            return True
        log.info("%s", description)
        try:
            action()
            return True
        except ClientError as error:
            code = error.response["Error"]["Code"]
            missing = code in MISSING_CODES or (
                code == "ValidationError" and "does not exist" in str(error)
            )
            if missing:
                log.info("  already gone")
                return True
            log.error("  failed: %s", error)
            self.failures.append(f"{description}: {error}")
            return False
        except Exception as error:  # noqa: BLE001 - report and continue with other resources
            log.error("  failed: %s", error)
            self.failures.append(f"{description}: {error}")
            return False

    def wait_until_gone(self, description: str, exists: Callable[[], bool], timeout: int = 900) -> None:
        if self.dry_run:
            return
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not exists():
                return
            time.sleep(10)
        message = f"timed out waiting for {description} to be deleted"
        log.error("  %s", message)
        self.failures.append(message)

    # ------------------------------------------------------------ IAM utilities
    def delete_role(self, role_name: str) -> None:
        """Delete an IAM role together with its inline and attached policies."""

        def action():
            for policy in self.iam.list_attached_role_policies(RoleName=role_name)["AttachedPolicies"]:
                self.iam.detach_role_policy(RoleName=role_name, PolicyArn=policy["PolicyArn"])
            for policy_name in self.iam.list_role_policies(RoleName=role_name)["PolicyNames"]:
                self.iam.delete_role_policy(RoleName=role_name, PolicyName=policy_name)
            for profile in self.iam.list_instance_profiles_for_role(RoleName=role_name)["InstanceProfiles"]:
                self.iam.remove_role_from_instance_profile(
                    InstanceProfileName=profile["InstanceProfileName"], RoleName=role_name
                )
            self.iam.delete_role(RoleName=role_name)

        self.run(f"delete IAM role {role_name}", action)

    def role_exists(self, role_name: str) -> bool:
        try:
            self.iam.get_role(RoleName=role_name)
            return True
        except ClientError:
            return False

    # -------------------------------------------------------------- 1. runtimes
    def delete_runtimes(self) -> None:
        log.info("== AgentCore Runtimes")
        control = self.client("bedrock-agentcore-control")
        runtimes = {}
        paginator = control.get_paginator("list_agent_runtimes")
        for page in paginator.paginate():
            for runtime in page["agentRuntimes"]:
                if runtime["agentRuntimeName"] in self.agent_names:
                    runtimes[runtime["agentRuntimeName"]] = runtime["agentRuntimeId"]

        self.runtime_roles: Set[str] = set()
        for name, runtime_id in runtimes.items():
            try:
                role_arn = control.get_agent_runtime(agentRuntimeId=runtime_id).get("roleArn")
                if role_arn:
                    self.runtime_roles.add(role_arn.rsplit("/", 1)[-1])
            except ClientError:
                pass

            self.run(
                f"delete AgentCore runtime {name} ({runtime_id})",
                lambda runtime_id=runtime_id: control.delete_agent_runtime(agentRuntimeId=runtime_id),
            )

        for name, runtime_id in runtimes.items():

            def exists(runtime_id=runtime_id) -> bool:
                try:
                    control.get_agent_runtime(agentRuntimeId=runtime_id)
                    return True
                except ClientError:
                    return False

            self.wait_until_gone(f"runtime {name}", exists)

        # Runtimes keep logging while they shut down, so remove their log groups
        # only after they are gone. Matching by name also catches earlier runtimes.
        for name in self.agent_names:
            self.run_log_group_delete(f"/aws/bedrock-agentcore/runtimes/{name}-")

    def run_log_group_delete(self, prefix: str) -> None:
        """Delete every log group whose name starts with the prefix."""
        logs = self.client("logs")
        for page in logs.get_paginator("describe_log_groups").paginate(logGroupNamePrefix=prefix):
            for group in page["logGroups"]:
                name = group["logGroupName"]
                self.run(f"delete log group {name}", lambda name=name: logs.delete_log_group(logGroupName=name))

    # --------------------------------------------------------------- 2. gateway
    def delete_gateway(self) -> None:
        log.info("== AgentCore Gateway")
        control = self.client("bedrock-agentcore-control")
        gateways = [
            item
            for page in control.get_paginator("list_gateways").paginate()
            for item in page["items"]
            if item["name"] == self.gateway_name
        ]
        if not gateways:
            log.info("no gateway named %s", self.gateway_name)
        self.gateway_roles: Set[str] = set()

        for summary in gateways:
            gateway_id = summary["gatewayId"]
            gateway = control.get_gateway(gatewayIdentifier=gateway_id)
            if gateway.get("roleArn"):
                self.gateway_roles.add(gateway["roleArn"].rsplit("/", 1)[-1])

            # The Cognito user pool is only referenced from the authorizer discovery URL.
            user_pool_id = None
            discovery_url = (
                gateway.get("authorizerConfiguration", {}).get("customJWTAuthorizer", {}).get("discoveryUrl", "")
            )
            match = re.search(r"cognito-idp\.[^/]+/([^/]+)", discovery_url)
            if match:
                user_pool_id = match.group(1)

            for page in control.get_paginator("list_gateway_targets").paginate(gatewayIdentifier=gateway_id):
                for target in page["items"]:
                    self.run(
                        f"delete gateway target {target['name']}",
                        lambda target=target: control.delete_gateway_target(
                            gatewayIdentifier=gateway_id, targetId=target["targetId"]
                        ),
                    )

            def targets_remain() -> bool:
                return bool(control.list_gateway_targets(gatewayIdentifier=gateway_id)["items"])

            self.wait_until_gone("gateway targets", targets_remain, timeout=300)
            self.run(
                f"delete gateway {self.gateway_name} ({gateway_id})",
                lambda: control.delete_gateway(gatewayIdentifier=gateway_id),
            )

            def gateway_exists() -> bool:
                try:
                    control.get_gateway(gatewayIdentifier=gateway_id)
                    return True
                except ClientError:
                    return False

            self.wait_until_gone("gateway", gateway_exists, timeout=300)
            self.run_log_group_delete(f"/aws/vendedlogs/bedrock-agentcore/gateway/APPLICATION_LOGS/{gateway_id}")
            self.run_log_group_delete(f"/aws/bedrock-agentcore/gateways/{gateway_id}")
            if user_pool_id:
                self.delete_user_pool(user_pool_id)

        # Roles: the per-deployment role, plus the role actually attached to the gateway.
        self.gateway_roles.add(f"NetOpsGatewayExecutionRole-{self.env}-{self.region}")
        for role_name in sorted(self.gateway_roles):
            if role_name == LEGACY_SHARED_GATEWAY_ROLE and not self.delete_shared_role:
                log.warning(
                    "keeping %s: older deployments share it across regions. Use "
                    "--delete-shared-gateway-role if nothing else uses it.",
                    role_name,
                )
                continue
            if self.dry_run and not self.role_exists(role_name):
                continue
            self.delete_role(role_name)
        if self.delete_shared_role and LEGACY_SHARED_GATEWAY_ROLE not in self.gateway_roles:
            if not self.dry_run and self.role_exists(LEGACY_SHARED_GATEWAY_ROLE):
                self.delete_role(LEGACY_SHARED_GATEWAY_ROLE)

    def delete_user_pool(self, user_pool_id: str) -> None:
        cognito = self.client("cognito-idp")

        def action():
            pool = cognito.describe_user_pool(UserPoolId=user_pool_id)["UserPool"]
            domain = pool.get("Domain")
            if domain:
                cognito.delete_user_pool_domain(UserPoolId=user_pool_id, Domain=domain)
                time.sleep(5)
            cognito.delete_user_pool(UserPoolId=user_pool_id)

        self.run(f"delete Cognito user pool {user_pool_id}", action)

    # --------------------------------------------------- 3. runtime build assets
    def delete_runtime_build_assets(self) -> None:
        log.info("== Runtime build assets (ECR, CodeBuild, roles, source uploads)")
        ecr = self.client("ecr")
        codebuild = self.client("codebuild")
        s3 = self.client("s3")
        sanitize = lambda name: re.sub(r"[-_]{2,}", "-", re.sub(r"[^a-z0-9_\-/]", "-", name.lower()))  # noqa: E731

        build_roles: Set[str] = set()
        for name in self.agent_names:
            repo = f"bedrock-agentcore-{sanitize(name)}"
            project = f"{repo}-builder"
            try:
                projects = codebuild.batch_get_projects(names=[project])["projects"]
                for item in projects:
                    build_roles.add(item["serviceRole"].rsplit("/", 1)[-1])
            except ClientError:
                pass
            self.run(f"delete CodeBuild project {project}", lambda project=project: codebuild.delete_project(name=project))
            self.run_log_group_delete(f"/aws/codebuild/{project}")
            self.run(
                f"delete ECR repository {repo} (and its images)",
                lambda repo=repo: ecr.delete_repository(repositoryName=repo, force=True),
            )
            self.delete_s3_prefix(f"bedrock-agentcore-codebuild-sources-{self.account_id}-{self.region}", f"{name}/")

        for role_name in sorted(build_roles | self.runtime_roles):
            if self.dry_run and not self.role_exists(role_name):
                continue
            self.delete_role(role_name)

        # Shared by every AgentCore project in the region: only remove when empty.
        shared_bucket = f"bedrock-agentcore-codebuild-sources-{self.account_id}-{self.region}"
        try:
            remaining = s3.list_objects_v2(Bucket=shared_bucket, MaxKeys=1).get("KeyCount", 0)
        except ClientError:
            return
        if remaining == 0:
            self.delete_bucket(shared_bucket)
        else:
            log.info("keeping shared bucket %s: it holds other AgentCore projects' sources", shared_bucket)

    # --------------------------------------------------------------- 4. Neptune
    def delete_graph(self) -> None:
        log.info("== Neptune Analytics graph")
        neptune = self.client("neptune-graph")
        graph_ids: List[str] = []
        if self.graph_id:
            graph_ids = [self.graph_id]
        else:
            for page in neptune.get_paginator("list_graphs").paginate():
                graph_ids += [g["id"] for g in page["graphs"] if g["name"] in GRAPH_NAMES]
        if not graph_ids:
            log.info("no Neptune Analytics graph found (use --graph-id if it has another name)")
        for graph_id in graph_ids:
            self.run(
                f"disable deletion protection on graph {graph_id}",
                lambda graph_id=graph_id: neptune.update_graph(graphIdentifier=graph_id, deletionProtection=False),
            )
            self.run(
                f"delete graph {graph_id} (no snapshot)",
                lambda graph_id=graph_id: neptune.delete_graph(graphIdentifier=graph_id, skipSnapshot=True),
            )

            def exists(graph_id=graph_id) -> bool:
                try:
                    neptune.get_graph(graphIdentifier=graph_id)
                    return True
                except ClientError:
                    return False

            self.wait_until_gone(f"graph {graph_id}", exists, timeout=1200)

    # ------------------------------------------------------------ 5. SAM stack
    def delete_stack(self) -> None:
        log.info("== SAM / CloudFormation stack %s", self.stack_name)
        cfn = self.client("cloudformation")
        self.retained_buckets: List[str] = []
        self.retained_keys: List[str] = []
        self.db_cluster: Optional[str] = None
        try:
            resources = cfn.describe_stack_resources(StackName=self.stack_name)["StackResources"]
        except ClientError:
            log.info("stack %s not found", self.stack_name)
            return
        for resource in resources:
            kind = resource["ResourceType"]
            physical = resource.get("PhysicalResourceId")
            if kind == "AWS::S3::Bucket" and physical:
                self.retained_buckets.append(physical)
            elif kind == "AWS::KMS::Key" and physical:
                self.retained_keys.append(physical)
            elif kind == "AWS::RDS::DBCluster" and physical:
                self.db_cluster = physical

        if self.env == "prod" and self.db_cluster:
            # The prod template sets DeletionProtection and a Retain policy on the database.
            rds = self.client("rds")
            self.run(
                f"disable deletion protection on {self.db_cluster}",
                lambda: rds.modify_db_cluster(DBClusterIdentifier=self.db_cluster, DeletionProtection=False, ApplyImmediately=True),
            )

        self.run(f"delete stack {self.stack_name}", lambda: cfn.delete_stack(StackName=self.stack_name))
        if self.dry_run:
            return
        waiter = cfn.get_waiter("stack_delete_complete")
        try:
            waiter.wait(StackName=self.stack_name, WaiterConfig={"Delay": 15, "MaxAttempts": 120})
        except Exception as error:  # noqa: BLE001
            message = f"stack {self.stack_name} did not delete cleanly: {error}"
            log.error(message)
            self.failures.append(message)

        if self.env == "prod" and self.db_cluster:
            rds = self.client("rds")
            self.delete_retained_database(rds)

    def delete_retained_database(self, rds) -> None:
        cluster = self.db_cluster

        def action():
            for member in rds.describe_db_clusters(DBClusterIdentifier=cluster)["DBClusters"][0]["DBClusterMembers"]:
                rds.delete_db_instance(DBInstanceIdentifier=member["DBInstanceIdentifier"], SkipFinalSnapshot=True)
            rds.delete_db_cluster(DBClusterIdentifier=cluster, SkipFinalSnapshot=True)

        self.run(f"delete retained database cluster {cluster}", action)

    # ------------------------------------------------- 6. retained / leftovers
    def delete_retained_resources(self) -> None:
        log.info("== Retained resources")
        for bucket in self.retained_buckets:
            self.delete_bucket(bucket)
        kms = self.client("kms")
        for key_id in self.retained_keys:
            self.run(
                f"schedule KMS key {key_id} for deletion in 7 days",
                lambda key_id=key_id: kms.schedule_key_deletion(KeyId=key_id, PendingWindowInDays=7),
            )
        self.run_log_group_delete(f"/aws/lambda/{self.stack_name}-")
        # AgentCore creates the runtime log groups itself, outside the stack.
        for name in self.stack_runtime_names:
            self.run_log_group_delete(f"/aws/bedrock-agentcore/runtimes/{name}-")

    def delete_s3_prefix(self, bucket: str, prefix: str) -> None:
        s3 = self.client("s3")

        def action():
            paginator = s3.get_paginator("list_object_versions")
            for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
                objects = [
                    {"Key": item["Key"], "VersionId": item["VersionId"]}
                    for item in page.get("Versions", []) + page.get("DeleteMarkers", [])
                ]
                for start in range(0, len(objects), 1000):
                    s3.delete_objects(Bucket=bucket, Delete={"Objects": objects[start : start + 1000], "Quiet": True})

        self.run(f"delete s3://{bucket}/{prefix}*", action)

    def delete_bucket(self, bucket: str) -> None:
        s3 = self.client("s3")

        def action():
            self.delete_s3_prefix_raw(s3, bucket)
            s3.delete_bucket(Bucket=bucket)

        self.run(f"empty and delete bucket {bucket}", action)

    @staticmethod
    def delete_s3_prefix_raw(s3, bucket: str) -> None:
        for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket):
            objects = [
                {"Key": item["Key"], "VersionId": item["VersionId"]}
                for item in page.get("Versions", []) + page.get("DeleteMarkers", [])
            ]
            for start in range(0, len(objects), 1000):
                s3.delete_objects(Bucket=bucket, Delete={"Objects": objects[start : start + 1000], "Quiet": True})

    # --------------------------------------------------------------------- main
    def execute(self) -> int:
        log.info("Account: %s  Region: %s  Environment: %s  Stack: %s", self.account_id, self.region, self.env, self.stack_name)
        self.runtime_roles = set()
        self.gateway_roles = set()
        self.retained_buckets = []
        self.retained_keys = []
        self.db_cluster = None

        # The SAM stack is read first so retained resources are known even when
        # an earlier step fails.
        if self.legacy_toolkit:
            log.info("== Legacy starter toolkit resources")
            self.delete_runtimes()
            self.delete_gateway()
            self.delete_runtime_build_assets()
        self.delete_graph()
        self.delete_stack()
        self.delete_retained_resources()

        if self.failures:
            log.error("Teardown finished with %d problem(s). Fix them and run the script again:", len(self.failures))
            for failure in self.failures:
                log.error("  - %s", failure)
            return 1
        log.info("Dry run complete, nothing was deleted." if self.dry_run else "Teardown complete.")
        return 0


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Delete every AWS resource created by the Agentic Network Operations sample.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--env", choices=["test", "prod"], default="test", help="Environment to delete (default: test)")
    parser.add_argument("--region", help="AWS region (default: AWS_REGION, else the environment default)")
    parser.add_argument("--stack-name", default=DEFAULT_STACK_NAME, help=f"SAM stack name (default: {DEFAULT_STACK_NAME})")
    parser.add_argument("--graph-id", default=os.getenv("NEPTUNE_GRAPH_ID"), help="Neptune Analytics graph id (default: NEPTUNE_GRAPH_ID)")
    parser.add_argument("--dry-run", action="store_true", help="List what would be deleted without deleting anything")
    parser.add_argument("--yes", "-y", action="store_true", help="Do not ask for confirmation")
    parser.add_argument("--force", action="store_true", help="Required for --env prod (deletes the protected database and KMS key)")
    parser.add_argument(
        "--legacy-toolkit",
        action="store_true",
        help="Also delete resources created by the earlier starter toolkit deploy scripts",
    )
    parser.add_argument(
        "--delete-shared-gateway-role",
        action="store_true",
        help=f"With --legacy-toolkit, also delete the account-wide role {LEGACY_SHARED_GATEWAY_ROLE}",
    )
    args = parser.parse_args()
    args.region = args.region or os.getenv("AWS_REGION") or DEFAULT_REGIONS[args.env]
    return args


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s", datefmt="%H:%M:%S")
    for noisy in ("botocore", "boto3", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    args = parse_arguments()

    if args.env == "prod" and not args.force and not args.dry_run:
        log.error("--env prod deletes protected resources. Re-run with --force to confirm.")
        return 2

    teardown = Teardown(args)
    if not args.dry_run and not args.yes:
        print(
            f"\nThis permanently deletes the '{args.env}' deployment in account {teardown.account_id}, "
            f"region {args.region} (stack '{args.stack_name}')."
        )
        if input(f"Type the region name ({args.region}) to continue: ").strip() != args.region:
            print("Aborted.")
            return 2
    return teardown.execute()


if __name__ == "__main__":
    sys.exit(main())
