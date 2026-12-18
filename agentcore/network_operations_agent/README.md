# Network Operations Agent

A Strands-based AI agent that provides intelligent operational decision support for electricity distribution network operations.

## Overview

The Network Operations Agent connects to one OAuth-protected service to answer complex operational questions:

1. **AgentCore Gateway**: Provides the Neptune Analytics graph-query tools together with PSR (Priority Services Register), workforce, postcode, and weather tools.

Gateway connects to the Neptune MCP Runtime using IAM authentication. The agent has no direct Neptune endpoint or runtime credential.

By combining the Gateway tools, the agent can:
- Identify affected properties during substation failures
- Rank substations by PSR customer impact
- Recommend optimal backfeed strategies
- Analyze multi-substation failure scenarios

## Deployment

The agent is deployed by the SAM template in the repository root, not from this directory. `agentcore/package_runtimes.py` exports the locked dependencies from `uv.lock`, installs them for Linux ARM64 (Python 3.13), zips them with `src/main.py` and the config files, and uploads the package. `sam deploy` then creates the `AgentRuntime` resource (named `netops_agent_<env>`) and passes it the Gateway ID and endpoint as environment variables. See the Quick Start in the [repository README](../../README.md).

The runtime starts with `opentelemetry-instrument main.py`, so traces and metrics appear in AgentCore Observability.

## Local testing

With a deployed Gateway, run the agent locally against it:

```bash
export AGENTCORE_GATEWAY_ID=<GatewayId stack output>
export AGENTCORE_GATEWAY_ENDPOINT=<GatewayUrl stack output>
uv run python test_local.py
```

## Project Structure

```
agentcore/network_operations_agent/
├── src/
│   ├── __init__.py           # Package initialization
│   └── main.py               # Runtime entrypoint and configuration
├── config.test.json          # Test environment config
├── config.prod.json          # Production environment config
└── README.md                 # This file
```

## Configuration

The agent uses JSON configuration files for environment-specific settings:

- `config.test.json`: Test environment (INFO logging)
- `config.prod.json`: Production environment (INFO logging)

The deployed runtime selects the file from its `NETOPS_ENV` environment variable and uses the Region it runs in.

### Configuration Format

```json
{
  "environment": "test",
  "aws_region": "us-east-1",
  "agentcore_gateway": {
    "gateway_id": "${AGENTCORE_GATEWAY_ID}",
    "endpoint": "${AGENTCORE_GATEWAY_ENDPOINT}"
  },
  "logging": {
    "level": "INFO",
    "format": "json"
  }
}
```

### Configuration Fields

#### AgentCore Gateway
- `gateway_id`: Gateway identifier for dynamic Cognito discovery (from gateway deployment)
- `endpoint`: Gateway MCP endpoint URL - the `resourceUrl` from the gateway (must be HTTPS)
  - Format: `https://{gateway-id}.gateway.bedrock-agentcore.{region}.amazonaws.com/mcp`

The SAM template sets these on the deployed runtime. To run the agent locally, set them yourself:

```bash
export AGENTCORE_GATEWAY_ID="your-gateway-id"
export AGENTCORE_GATEWAY_ENDPOINT="https://your-gateway-id.gateway.bedrock-agentcore.us-east-1.amazonaws.com/mcp"
```

#### Logging
- `level`: Log level (DEBUG, INFO, WARNING, ERROR)
- `format`: Log format (json or text)

## Usage

### Loading Configuration

```python
from src.config import AgentConfig

# Load configuration from file
config = AgentConfig.load_from_file("config.test.json")

# Access configuration values
print(f"Environment: {config.environment}")
print(f"AWS Region: {config.aws_region}")
print(f"Gateway ID: {config.agentcore_gateway.gateway_id}")
```

### Configuration Validation

The configuration loader performs comprehensive validation:

1. **File existence**: Checks if config file exists
2. **JSON validity**: Validates JSON syntax
3. **Required fields**: Ensures all required fields are present
4. **Field validation**: Validates individual field values (e.g., HTTPS URLs)
5. **Fail-fast**: Raises clear error messages if validation fails

## Requirements

- Python 3.13+
- boto3 (for AWS SDK)
- strands (for agent framework)

## Next Steps

1. Deploy the sample with the SAM template (see the repository README).
2. Ask the agent a question with `aws bedrock-agentcore invoke-agent-runtime`.
3. Inspect its tool calls in AgentCore Observability in the CloudWatch console.

## Demonstration Data

This agent is a demonstration project. Its example network, customer, PSR, workforce, and operational data are synthetic and must not be treated as production data.

## License

Project-authored code and synthetic data are licensed under [MIT-0](../../LICENSE).
