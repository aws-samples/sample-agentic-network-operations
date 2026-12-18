# Neptune MCP Server Runtime

This directory contains the entrypoint and pinned dependency for the AWS Labs Amazon Neptune MCP Server, which runs on AgentCore Runtime as a target of AgentCore Gateway. The runtime, its IAM role, and the Gateway target are defined in the repository's `template.yaml`.

## Overview

The Neptune MCP Runtime exposes Neptune Analytics graph tools through MCP. It runs the official `awslabs.amazon-neptune-mcp-server` package from PyPI without modifications, so it can be updated from the upstream AWS Labs repository.

The Network Operations Agent connects only to AgentCore Gateway. Gateway invokes this runtime as an MCP server target using its execution role and SigV4 authentication; the agent does not hold a Neptune runtime endpoint, OAuth client, or secret.

## Architecture

```
┌─────────────────────────────────┐
│  Network Operations Agent        │
└──────────────┬──────────────────┘
               │ OAuth
               ▼
┌─────────────────────────────────┐
│  AgentCore Gateway              │
└──────────────┬──────────────────┘
               │ SigV4
               ▼
┌─────────────────────────────────┐
│  Neptune MCP Server             │
│  (AgentCore Runtime)            │
│  ┌───────────────────────────┐  │
│  │ AWS Labs MCP Server       │  │
│  │ (awslabs.amazon-neptune-  │  │
│  │  mcp-server)              │  │
│  └───────────┬───────────────┘  │
└──────────────┼──────────────────┘
               │ AWS SDK
               ▼
        ┌──────────────┐
        │   Neptune    │
        │  Analytics   │
        │   Graph      │
        └──────────────┘
```

## Deployment

The runtime is deployed by the SAM template, not from this directory. Follow the Quick Start in the [repository README](../../README.md):

1. `agentcore/package_runtimes.py` installs `requirements.txt` for Linux ARM64 (Python 3.13), zips it with `main.py`, and uploads the package to the stack's data bucket.
2. `sam deploy` with `NeptuneGraphId` and `McpServerCodeKey` set creates:
   - `NeptuneMcpRuntime`: an AgentCore runtime (MCP protocol, PUBLIC network mode) named `netops_neptune_mcp_<env>`, with `NEPTUNE_GRAPH_ID` and `LOG_LEVEL` environment variables
   - `NeptuneMcpRuntimeRole`: read-only query access to the one graph, plus CloudWatch Logs, X-Ray and metrics
   - `NeptuneMcpGatewayTarget`: the Gateway target that calls this runtime

The runtime listens for streamable HTTP on port 8000 at `/mcp`, as AgentCore Runtime expects for the MCP protocol.

## Gateway Authentication

AgentCore Gateway invokes the runtime with its execution role. Its target configuration uses an IAM credential provider with `bedrock-agentcore` as the SigV4 service and forwards `Mcp-Session-Id` in both directions.

The Gateway execution role requires `bedrock-agentcore:InvokeAgentRuntime` limited to this runtime ARN. The runtime does not require a separate Cognito client for this path.

The Network Operations Agent obtains an OAuth token only for Gateway and discovers the Neptune tools from Gateway's unified catalog.

## Local Development

For local development, install the pinned runtime dependencies and run the
AgentCore-compatible entrypoint.

### Run Locally

```bash
# Install the pinned runtime dependency.
python -m pip install -r agentcore/neptune_mcp_runtime/requirements.txt

# Set your Neptune Analytics graph ID.
export NEPTUNE_GRAPH_ID="g-your-graph-id"

# Optional: defaults to us-east-1.
export AWS_REGION="us-east-1"

# Run the streamable HTTP server.
./agentcore/neptune_mcp_runtime/run_local.sh
```

The runtime uses streamable HTTP, matching the AgentCore Runtime deployment.
For an end-to-end check, deploy the runtime, update its Gateway target, and
invoke the topology tools through AgentCore Gateway.

### Test the Local MCP Transport

With the same dependencies, graph ID, AWS credentials, and region configured,
run:

```bash
python agentcore/neptune_mcp_runtime/test_local_mcp.py
```

The test starts a temporary local runtime on an available loopback port, checks
the documented MCP tool catalog, and invokes an openCypher query and schema
request over streamable HTTP. It does not conflict with a separately running
`run_local.sh` server.

## MCP Tools

The Network Operations Agent discovers the upstream MCP tool catalog through
AgentCore Gateway at runtime. With the pinned Neptune MCP server version, the
agent uses the following Neptune Analytics tools:

### 1. `run_opencypher_query`

Execute an openCypher query against the Neptune Analytics graph.

### 2. `get_graph_schema`

Retrieve the graph schema so the agent can identify valid node labels, edge
types, and properties before querying.

### 3. `get_graph_status`

Check whether the Neptune Analytics graph is available.

Verify the catalog through Gateway after updating the pinned upstream package.
This sample does not expose Gremlin queries.

## Updating to New Versions

To update to a new version of the AWS Labs Neptune MCP server:

1. **Update `requirements.txt`**:
   ```text
   awslabs.amazon-neptune-mcp-server==<new version>
   ```

2. **Test Locally**:
   ```bash
   source .venv/bin/activate
   python -m pip install -r agentcore/neptune_mcp_runtime/requirements.txt
   export NEPTUNE_GRAPH_ID="g-your-graph-id"
   ./agentcore/neptune_mcp_runtime/run_local.sh
   ```

3. **Redeploy**: run `agentcore/package_runtimes.py` again and pass the new `McpServerCodeKey` to `sam deploy` (see the repository README).

4. **Validate**:
   - Confirm Gateway discovers the expected tools
   - Test an openCypher query and schema retrieval through Gateway
   - Verify CloudWatch logs

## Troubleshooting

### Runtime Fails to Start

**Symptom**: Runtime stuck in "CREATING" status

**Solutions**:
- Check CloudWatch logs for errors
- Verify IAM role has Neptune Analytics permissions
- Verify the code package built for Linux ARM64 (rerun `agentcore/package_runtimes.py`)
- Check NEPTUNE_ENDPOINT environment variable format

### Gateway Authentication Fails

**Symptom**: The Network Operations Agent receives a 401 response from
AgentCore Gateway.

**Solutions**:
- Verify the Gateway JWT authorizer and allowed client configuration.
- Verify the agent has the configured Gateway ID and HTTPS endpoint.
- Check the agent runtime logs for OAuth token-acquisition errors.

### Gateway Cannot Invoke the Runtime

**Symptom**: Gateway reports `AccessDenied` or cannot synchronize the Neptune
MCP Runtime target.

**Solutions**:
- Verify the target references the intended runtime ARN and region.
- Verify the Gateway execution role has `bedrock-agentcore:InvokeAgentRuntime`
  limited to that runtime ARN.
- Verify the runtime target status is `READY` before deploying the agent.

### Query Fails

**Symptom**: Query execution errors

**Solutions**:
- Verify Neptune Analytics graph is in "Available" status
- Check openCypher query syntax
- Verify IAM role has `neptune-graph:ExecuteQuery` permission
- Check CloudWatch logs for detailed error messages

### Permission Denied

**Symptom**: IAM permission errors

**Solutions**:
- Verify IAM role has required permissions:
  - `neptune-graph:ExecuteQuery`
  - `neptune-graph:GetGraph`
  - `neptune-graph:GetGraphSummary`
- Check IAM role trust policy allows bedrock-agentcore.amazonaws.com
- Verify graph ARN in IAM policy matches deployed graph

### Query Timeout

**Symptom**: Query exceeds maximum execution time

**Solutions**:
- Simplify query
- Add LIMIT clause to reduce result set
- Optimize graph structure
- Check Neptune Analytics query timeout settings

## Cleanup

`teardown.py` in the repository root deletes the runtime together with the rest of the sample. See the Teardown section of the [repository README](../../README.md).

## Monitoring

### CloudWatch Logs

View runtime logs in CloudWatch:

```bash
# View logs
aws logs tail /aws/bedrock-agentcore/runtimes/<runtime-id>-DEFAULT --follow

# Filter for errors
aws logs filter-log-events \
  --log-group-name /aws/bedrock-agentcore/runtimes/<runtime-id>-DEFAULT \
  --filter-pattern "ERROR"
```

### Metrics

Monitor runtime health:
- Query execution time
- Query success/failure rate
- Authentication success/failure rate
- Runtime availability

## Support

For issues or questions:
- Check CloudWatch logs for detailed error messages
- Review AWS Labs Neptune MCP server documentation
- Check Neptune Analytics documentation
- Review AgentCore Runtime documentation

## Files

- `main.py`: Streamable HTTP runtime entrypoint
- `requirements.txt`: Pinned Neptune MCP server package
- `run_local.sh`: Local runtime launcher
- `test_local_mcp.py`: MCP development test utility
- `README.md`: This file
