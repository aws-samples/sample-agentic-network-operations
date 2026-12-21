"""Regression tests for the Gateway-only agent architecture and its SAM template."""

import importlib.util
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import yaml


REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
AGENT_MAIN_PATH = REPOSITORY_ROOT / "agentcore/network_operations_agent/src/main.py"
TEMPLATE_PATH = REPOSITORY_ROOT / "template.yaml"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class _TemplateLoader(yaml.SafeLoader):
    """YAML loader that keeps CloudFormation intrinsic functions as plain data."""


def _intrinsic(loader, tag_suffix, node):
    name = "Ref" if tag_suffix == "Ref" else f"Fn::{tag_suffix}"
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
        if tag_suffix == "GetAtt":
            value = value.split(".", 1)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_mapping(node, deep=True)
    return {name: value}


_TemplateLoader.add_multi_constructor("!", _intrinsic)

agent_main = load_module("network_operations_agent_main", AGENT_MAIN_PATH)
TEMPLATE = yaml.load(TEMPLATE_PATH.read_text(), Loader=_TemplateLoader)
RESOURCES = TEMPLATE["Resources"]


def configure_deployment_environment(monkeypatch):
    monkeypatch.setenv("AGENTCORE_GATEWAY_ID", "netops-gateway-test")
    monkeypatch.setenv(
        "AGENTCORE_GATEWAY_ENDPOINT",
        "https://netops-gateway-test.gateway.bedrock-agentcore.us-east-1.amazonaws.com/mcp",
    )


def test_agent_configuration_only_requires_gateway(monkeypatch):
    configure_deployment_environment(monkeypatch)
    config = agent_main.AgentConfig.load_from_file(
        REPOSITORY_ROOT / "agentcore/network_operations_agent/config.test.json"
    )

    assert config.agentcore_gateway.gateway_id
    assert not hasattr(config, "neptune_mcp")


def test_network_agent_discovers_tools_from_gateway_only(monkeypatch):
    configure_deployment_environment(monkeypatch)
    config = agent_main.AgentConfig.load_from_file(
        REPOSITORY_ROOT / "agentcore/network_operations_agent/config.test.json"
    )
    gateway_tools = Mock()
    gateway_tools.get_tools.return_value = [Mock(tool_name="get_graph_schema")]

    with (
        patch.object(agent_main, "OAuthTokenManager") as oauth_manager,
        patch.object(
            agent_main,
            "AgentCoreGatewayTools",
            return_value=gateway_tools,
        ) as gateway_tools_class,
        patch.object(agent_main, "BedrockModel"),
        patch.object(agent_main, "Agent") as strands_agent,
    ):
        agent = agent_main.NetworkOperationsAgent(config)

    gateway_tools_class.assert_called_once_with(oauth_manager.return_value, config)
    gateway_tools.initialize_client.assert_called_once()
    gateway_tools.get_tools.assert_called_once()
    assert not hasattr(agent, "neptune_tools")
    assert strands_agent.call_args.kwargs["tools"] == gateway_tools.get_tools.return_value


def test_neptune_runtime_target_uses_gateway_iam_and_sessions():
    target = RESOURCES["NeptuneMcpGatewayTarget"]["Properties"]
    endpoint_template = target["TargetConfiguration"]["Mcp"]["McpServer"]["Endpoint"]["Fn::Sub"][0]

    assert target["Name"] == "NeptuneMCPRuntimeTarget"
    # The runtime ARN must be URL-encoded in the invocation endpoint.
    assert "/runtimes/arn%3A" in endpoint_template
    assert "%3Aruntime%2F${RuntimeId}" in endpoint_template
    assert endpoint_template.endswith("/invocations?qualifier=DEFAULT")
    assert target["CredentialProviderConfigurations"] == [
        {
            "CredentialProviderType": "GATEWAY_IAM_ROLE",
            "CredentialProvider": {
                "IamCredentialProvider": {
                    "Service": "bedrock-agentcore",
                    "Region": {"Ref": "AWS::Region"},
                }
            },
        }
    ]
    assert target["MetadataConfiguration"] == {
        "AllowedRequestHeaders": ["Mcp-Session-Id"],
        "AllowedResponseHeaders": ["Mcp-Session-Id"],
    }


def test_gateway_role_can_only_invoke_its_targets():
    statements = RESOURCES["GatewayRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    actions = {statement["Action"] for statement in statements}

    assert actions == {"lambda:InvokeFunction", "bedrock-agentcore:InvokeAgentRuntime"}
    lambda_resources = next(s["Resource"] for s in statements if s["Action"] == "lambda:InvokeFunction")
    assert {r["Fn::GetAtt"][0] for r in lambda_resources} == {
        "PSRLookupFunction",
        "WorkforceRouterFunction",
        "PostcodeToGeoFunction",
        "WeatherForecastFunction",
    }


def test_every_lambda_tool_is_a_gateway_target():
    targets = {
        resource["Properties"]["TargetConfiguration"]["Mcp"]["Lambda"]["LambdaArn"]["Fn::GetAtt"][0]
        for resource in RESOURCES.values()
        if resource["Type"] == "AWS::BedrockAgentCore::GatewayTarget"
        and "Lambda" in resource["Properties"]["TargetConfiguration"]["Mcp"]
    }
    assert targets == {"PSRLookupFunction", "WorkforceRouterFunction", "PostcodeToGeoFunction", "WeatherForecastFunction"}


def test_agent_model_permission_matches_agent_model():
    model_id = "global.anthropic.claude-sonnet-5-5"
    assert f'model_id="{model_id}"' in AGENT_MAIN_PATH.read_text()
    assert TEMPLATE["Parameters"]["ModelInferenceProfileId"]["Default"] == model_id


def test_heartbeat_wrapper_keeps_quiet_streams_alive():
    import asyncio

    async def quiet_stream():
        yield "first"
        await asyncio.sleep(0.35)  # the model is writing a long tool call
        yield "second"

    async def collect():
        return [event async for event in agent_main.with_heartbeat(quiet_stream(), interval=0.1)]

    events = asyncio.run(collect())
    items = [item for is_heartbeat, item in events if not is_heartbeat]
    heartbeats = [event for event in events if event[0]]

    assert items == ["first", "second"]
    assert len(heartbeats) >= 2


def test_agent_token_limit_allows_long_multi_tool_answers():
    assert "max_tokens=32000" in AGENT_MAIN_PATH.read_text()


def test_gateway_uses_cognito_client_credentials():
    gateway = RESOURCES["Gateway"]["Properties"]
    client = RESOURCES["GatewayUserPoolClient"]["Properties"]

    assert gateway["AuthorizerType"] == "CUSTOM_JWT"
    assert gateway["AuthorizerConfiguration"]["CustomJWTAuthorizer"]["AllowedClients"] == [
        {"Ref": "GatewayUserPoolClient"}
    ]
    assert client["AllowedOAuthFlows"] == ["client_credentials"]
    assert client["GenerateSecret"] is True
