# Agentic Operations for the Unicorn Power Electricity Distribution Network

A comprehensive graph database model of a realistic UK electricity distribution network for the North West England region, operated by the fictional companies **Unicorn Energy Networks** (DNO) with retail supply by **Unicorn Power**.

**Built for AI Agent Demos**: This project uses Amazon Neptune Analytics for serverless graph analytics, optimized for AI agent integration and proof-of-concept demonstrations.

**Demo data notice**: Real town names and coordinates are used only as geographic references. Network, customer, PSR, workforce, and operational records are synthetic. This repository contains no real customer, PSR, or live operational data.

## Demo questions

![Example question](image.png)

After deploying (see [Quick Start](#quick-start)), send each question to the agent with the `invoke-agent-runtime` command shown in step 7.

> "which primary substations are fed from the grid supply point in cumbria?"

This demonstrates the agents ability to compose multiple cypher queries from a natural language prompt and to understand the network graph; the agent is not specialised in any way to this task and has no prior knowledge of the graph in the demo code.

> "The Southport and Wigan primary substations have failed. Which primary substation should I backfeed from to get the most people on the PSR register back on supply?"

This demonstrates the agent's ability to use multiple tools, compose complex cypher queries to traverse the network graph and determine the numbers of properties affected, correlate this to data in the PSR register and make intelligent decisions about how to resolve the problem; in this instance it will typically realise that both substations can be backfed rather than answering the question as posed.

> "there is a transformer fault at the Wigan primary substation, who do I have available to fix it?"

This shows the ability to select the appropriate tool and map natural language to available skills

> "Is there any heavy rainfall due in the Warrington area over the next week?"

This shows the agent's ability to use multiple tools to translate a place name into a geolocation and look at the weather forecast for that area to see if weather conditions will pose a challenge to network operations or engineer dispatch activities.

> "Will next week's weather forecast impact any substations in the North West?"

This shows the agent's ability to chain together multiple tools to look at the netowork topology to find substations in a given area and check the weather at a representative sample of locations.

## Quick Links

- **[QUICK_START.md](documents/QUICK_START.md)** - 5-minute setup guide
- **[NEPTUNE_ANALYTICS_SETUP.md](documents/NEPTUNE_ANALYTICS_SETUP.md)** - Detailed setup instructions
- **[AI_AGENT_INTEGRATION.md](documents/AI_AGENT_INTEGRATION.md)** - AI agent query guide
- **[Graph Schema.md](documents/graph_schema.md)** - Complete graph schema reference

## Overview

This project models a complete electricity distribution network serving 10,000 properties across North West England, including:

- **Geographic Coverage**: Greater Manchester, Merseyside, Lancashire, Cheshire, and Cumbria
- **Major Cities**: Manchester, Liverpool, Preston, Chester, Carlisle, Blackpool, Bolton, Warrington
- **Network Components**: Grid Supply Points, Primary Substations, Secondary Substations, Properties
- **Real Geography**: Actual postcodes (M, L, PR, CH, CA, FY, BL, WA) and coordinates
- **Companies**:
  - Unicorn Energy Networks (Distribution Network Operator)
  - Unicorn Power (Electricity Retailer)


Note, the distribution network is entirely synthetic and is for demo'ing capabilities of agents; actual spatial reality such as appropriate physical distance between properties and substations is not well represented.

## Architecture

![Architecture showing the Network Operations Agent on AgentCore Runtime calling its tools through AgentCore Gateway](AgenticNetworkOperations.png)

The numbers in the diagram follow a request through the system:

1. An operator asks a natural language question through the web UI or the AWS CLI, which invokes the Network Operations Agent on AgentCore Runtime.
2. The agent uses Claude Sonnet 5.5 in Amazon Bedrock to understand the intent and decide which tools to call.
3. The agent calls those tools through AgentCore Gateway, using an OAuth token from Amazon Cognito.
4. The Gateway forwards each request to its target using the Gateway IAM role. Graph queries go to the Neptune MCP Server, which runs on its own AgentCore Runtime. Other requests go to the PSR lookup, workforce router, postcode, or weather forecast tool.
5. The Neptune MCP Server runs the agent's openCypher queries against Neptune Analytics. The workforce router tool reads from Amazon Aurora, and the postcode and weather forecast tools call external APIs.

The agent then reasons over the combined results to produce recommendations for the operator. Agent and Gateway logs, metrics, and traces go to Amazon CloudWatch.

The editable source for the diagram is [documents/architecture.drawio](documents/architecture.drawio).

### Technology Stack

- **Database**: Amazon Neptune Analytics (Serverless Graph Analytics)
- **Query Language**: openCypher (for AI agent queries and analytics)
- **Data Format**: CSV (nodes and edges)
- **Infrastructure**: AWS SAM template (AgentCore Runtime, Gateway, Cognito, Lambda, Aurora, S3, IAM) and the AWS CLI for the graph import
- **Region**: us-east-1 (Development/Test)
- **Python**: 3.13 virtual environment

## Useful Links

- Cyper query generation - tools vs. LLMs https://memgraph.com/blog/tools-vs-cypher-generation-in-graph-database note the Neptune MCP server has a tool to return the schema

### Model Choice

Currently using: Claude Sonnet 5.5 (`global.anthropic.claude-sonnet-5-5`, set in `agentcore/network_operations_agent/src/main.py`)
Lighter alternative: Claude Haiku 5.5 (`global.anthropic.claude-haiku-5-5`)

Claude 5.5 models reject the `temperature` parameter, so the agent does not set it. Before changing the model, confirm the inference profile exists in your region with `aws bedrock list-inference-profiles --region <region>`.

Sonnet provides superior reasoning capabilities e.g. when prompted with "The Southport Primary and Wigan Primary primary substations have failed. Which primary substation should I backfeed from to get the most people on the PSR register back on supply?" Sonnet will realise that both substations can be backfed from a common alternative primary and recommend that thus getting the highest total PSR customers online, rather than taking the query at face value and recommending an alternative for Wigan only (with Wigan having the most PSR customers out of the two).

### Why Neptune Analytics?

**Key Design Decision**: This project uses **Neptune Analytics** instead of Neptune Database for several strategic reasons:

1. **Static Graph Data**: The network topology doesn't change frequently - perfect for import-once, query-many scenarios
2. **Demo-Focused**: Designed to showcase AI agent capabilities, not transactional workloads
3. **Serverless Simplicity**: No cluster management, VPC setup, or ongoing infrastructure costs
4. **Cost-Effective**: Pay-per-query model vs always-on cluster charges
5. **Faster Setup**: Import CSV files and start querying immediately
6. **Agent-Optimized**: Built for analytical queries that AI agents excel at

**When to use Neptune Database instead:**
- Real-time graph updates required
- Transactional workloads with frequent writes
- Sub-millisecond query latency needed
- Complex multi-tenant applications

**When to use Neptune Analytics (this project):**
- Static or slowly-changing graph data ✓
- Analytical queries and pattern matching ✓
- Demo and proof-of-concept projects ✓
- AI agent integration ✓
- Cost-sensitive deployments ✓

### Vector Search Decision

**Key Design Decision**: This project does **not** enable vector similarity search in Neptune Analytics.

**Rationale:**
- **Structured data**: Network topology uses structured attributes (IDs, addresses, numeric values)
- **Graph queries**: Use cases focus on traversals, relationships, and aggregations
- **No unstructured text**: No equipment logs, maintenance notes, or documentation to embed
- **Simplicity**: Vector search adds complexity and cost without clear benefit for this demo

**When to reconsider:**
- Adding unstructured data (maintenance logs, incident reports, technical documentation)
- Need semantic similarity queries ("find similar network configurations")
- Building RAG applications that combine graph structure with semantic search
- Anomaly detection based on consumption pattern similarity

For this demo, **structural graph queries with openCypher** provide all needed functionality.

### Bedrock Knowledgebase GraphRAG vs Direct use of Neptune Analytics

**Key Design Decision**: This project uses **direct Neptune Analytics integration** rather than Bedrock Knowledge Bases GraphRAG.

**Why Direct Integration:**
- **Pre-existing structured graph**: Network topology is already defined with specific node types (substations, properties) and relationships (FEEDS, SUPPLIES, CONNECTS)
- **Operational queries**: AI agents need to traverse the actual network infrastructure (e.g., "which properties are downstream of SS001?")
- **Domain-specific relationships**: Electrical network relationships are meaningful infrastructure connections, not document relationships
- **Query precision**: openCypher queries against the network schema provide exact topology traversals

**Why NOT Bedrock KB GraphRAG:**
- GraphRAG is designed for **unstructured documents** (PDFs, text files) stored in S3
- It automatically extracts entities and builds graphs connecting document chunks and extracted entities
- The resulting graph represents cross-document relationships, not physical infrastructure
- Cannot import pre-existing structured graphs like our electricity network topology
- Optimized for semantic search across documents, not network traversal

### Neptune MCP Server Integration via AgentCore Runtime

**Key Design Decision**: This project deploys the [Amazon Neptune MCP Server](https://github.com/awslabs/mcp/tree/main/src/amazon-neptune-mcp-server) as an **AgentCore Runtime target of AgentCore Gateway**. The Network Operations Agent uses one authenticated Gateway MCP endpoint; Gateway then routes topology requests to the Neptune runtime and operational requests to Lambda targets.

**Current Architecture:**
```
Network Operations Agent → AgentCore Gateway → Neptune MCP Server (AgentCore Runtime) → Neptune Analytics
                                           └→ Lambda targets (PSR, workforce, postcode, weather)
```

**Why Gateway fronts the runtime:**
- **Single agent integration**: Agents need only the Gateway URL and its OAuth configuration.
- **Centralized controls**: Gateway is the point for tool exposure, policy enforcement, audit logging, and future target additions.
- **IAM service-to-service authentication**: Gateway signs requests to the runtime with SigV4; the agent does not receive runtime credentials.
- **Efficient MCP sessions**: Gateway forwards `Mcp-Session-Id` to reuse the runtime MCP session.
- **Preserved runtime benefits**: The official AWS Labs Neptune MCP server remains an independently scalable runtime.

**Why NOT Lambda Wrapper:**
- Would require replicating Neptune MCP server functionality in custom Lambda code
- More code to maintain and test
- Lambda cold starts for graph queries
- Loses benefits of the official AWS Labs implementation

**Neptune MCP Server Capabilities:**
1. **Run Queries**: Execute openCypher queries against Neptune Analytics
2. **Get Schema**: Retrieve graph schema as text for agent context
3. **Check Status**: Verify graph availability before querying

**References:**
- [Amazon Neptune MCP Server](https://github.com/awslabs/mcp/tree/main/src/amazon-neptune-mcp-server)
- [AWS Bedrock AgentCore Developer Guide - MCP servers targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-target-MCPservers.html)

### Network Scale

```
Grid Supply Points: 3
├── Primary Substations: 20
│   ├── Secondary Substations: ~150
│   │   └── Properties: 10,000
│   └── Protection Devices: ~40
└── Total Graph: ~10,213 vertices, ~10,200+ edges
```

### Property Distribution

- **75% Residential**: Houses (50%), Flats (25%)
- **20% Commercial**: Shops (10%), Offices (10%)
- **5% Industrial**: Factories (3%), Warehouses (2%)

## Quick Start

Everything is deployed with the AWS SAM CLI and the AWS CLI from the repository root.

### Setup

Install these tools first. The versions are the ones this guide was tested with; older versions may lack commands or options the steps use.

| Tool | Version | Used for |
|---|---|---|
| [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) | 2.31.14 or later | Graph import, stack outputs, and `aws bedrock-agentcore invoke-agent-runtime` (older releases don't have the `bedrock-agentcore` commands) |
| [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) | 1.144.0 or later | Building and deploying `template.yaml` |
| [Python](https://www.python.org/downloads/) | 3.13 | The setup and teardown scripts, and `sam build` for the Python 3.13 Lambda functions |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | 0.10.6 or later | Packaging the AgentCore runtimes for Linux ARM64 |

Check the installed versions, then install the Python dependency (`boto3`) for the scripts:

```bash
aws --version
sam --version
python3 --version
uv --version

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Configure AWS credentials for the target account (for example with `aws configure`), and confirm that the account can use the Claude Sonnet 5.5 global inference profile (`global.anthropic.claude-sonnet-5-5`) in Amazon Bedrock. Accounts using Anthropic models for the first time may need to submit use case details in the Amazon Bedrock console.

Run the remaining steps from the repository root with the virtual environment active.

The commands below use us-east-1. To use another Region, change `--region` (and `REGION`) in every command. Check that [AgentCore](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html) and Neptune Analytics are available there.

```bash
export REGION=us-east-1
export STACK=nw-england-network
stack_output() {
  aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}
```

### 1. Deploy the Data Infrastructure

The first deploy creates the Lambda tools, the Aurora workforce database, the S3 bucket for the graph data, and the Neptune Analytics import role. The AgentCore resources are skipped until the graph exists (step 5).

```bash
sam build
sam deploy --region "$REGION" --stack-name "$STACK" \
  --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM --resolve-s3 --no-confirm-changeset \
  --parameter-overrides Environment=test
```

IAM role names include the stack name, so use a different stack name for each deployment in the same account and Region.

### 2. Generate and Export Data (optional, skip for the demo)

The repository already includes the network CSV files in `neptune_csv/` and a matching Priority Services Register in `src/lambda_psr_lookup_tool/psr_register.json`, so you can skip this step and use them as they are.

The generator has no fixed random seed, so running it creates a different network and a different `psr_register/psr_register.json`. If you regenerate the data, copy the new register to `src/lambda_psr_lookup_tool/psr_register.json` and redeploy the stack, otherwise the PSR tool looks up postcodes that are not in your graph and the example answers change.

```bash
python src/generate_network_data.py
python src/export_network_to_csv.py --input network_data.json --output-dir neptune_csv
cp psr_register/psr_register.json src/lambda_psr_lookup_tool/psr_register.json
```

### 3. Create the Neptune Analytics Graph

```bash
aws s3 sync neptune_csv/ "s3://$(stack_output NeptuneDataBucketName)/network/" --region "$REGION"

# Create the graph and import the data in one step. This takes 5-10 minutes.
aws neptune-graph create-graph-using-import-task \
  --graph-name nw-england-electricity-network \
  --source "s3://$(stack_output NeptuneDataBucketName)/network/" \
  --format CSV \
  --role-arn "$(stack_output NeptuneAnalyticsImportRoleArn)" \
  --min-provisioned-memory 32 \
  --max-provisioned-memory 32 \
  --public-connectivity \
  --deletion-protection \
  --replica-count 0 \
  --region "$REGION"

export NEPTUNE_GRAPH_ID=<graphId from the output>
aws neptune-graph get-import-task --task-identifier <taskId from the output> --region "$REGION" --query status
```

Wait until the import task reports `SUCCEEDED`. Public connectivity is required: the Neptune MCP Server runtime runs in AgentCore's PUBLIC network mode and cannot reach a VPC-only graph. Every request is still authenticated with IAM (SigV4).

### 4. Initialise the Workforce Database

The workforce tool returns "database unavailable" until the Aurora database has its schema and sample engineers:

```bash
python src/workforce_db/init_aurora_db.py \
  --cluster-arn "$(stack_output WorkforceDBClusterArn)" \
  --secret-arn "$(stack_output WorkforceDBSecretArn)" \
  --region "$REGION"
```

### 5. Package the AgentCore Runtimes

AgentCore Runtime runs Python code from a .zip in Amazon S3. This script installs each runtime's dependencies for Linux ARM64, zips them with the code, uploads both packages to the data bucket, and prints the template parameters that point at them:

```bash
CODE_KEYS=$(python agentcore/package_runtimes.py --region "$REGION" --stack-name "$STACK")
echo "$CODE_KEYS"   # AgentCodeKey=runtimes/agent/<hash>.zip McpServerCodeKey=runtimes/neptune-mcp/<hash>.zip
```

Run it again after changing the agent or MCP server code; the keys change with the code, so the next deploy updates the runtimes.

### 6. Deploy the AgentCore Layer

The second deploy adds the Amazon Cognito user pool, the Neptune MCP Server runtime, the AgentCore Gateway with its five targets, and the Network Operations Agent runtime:

```bash
sam deploy --region "$REGION" --stack-name "$STACK" \
  --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM --resolve-s3 --no-confirm-changeset \
  --parameter-overrides Environment=test NeptuneGraphId="$NEPTUNE_GRAPH_ID" $CODE_KEYS
```

Each deploy takes several minutes. The second one waits for both runtimes to become ready.

### 7. Ask the Agent a Question

```bash
export SESSION_ID="$(uuidgen)-netops-session"   # reuse this value to ask follow-up questions in the same conversation

aws bedrock-agentcore invoke-agent-runtime \
  --region "$REGION" \
  --agent-runtime-arn "$(stack_output AgentRuntimeArn)" \
  --runtime-session-id "$SESSION_ID" \
  --cli-binary-format raw-in-base64-out \
  --cli-read-timeout 0 \
  --payload '{"prompt":"Which primary substations are fed from the grid supply point in Cumbria?"}' \
  response.txt
```

The command itself prints only the session ID and a status code. The agent's answer is streamed into `response.txt`, one event per `data:` line, and the last event holds the full answer. Print it with:

```bash
python3 -c "import json; e = [json.loads(json.loads(l[6:])) for l in open('response.txt') if l.startswith('data: ')][-1]; print(e.get('response') or e)"
```

A few things to know:

- **Multi-tool questions take a minute or two.** The agent can be quiet for a minute while the model writes a tool call, and the AWS CLI gives up after 60 seconds by default. `--cli-read-timeout 0` removes that limit, and the agent also sends a heartbeat event every 15 seconds.
- **Quotes in questions.** A question with an apostrophe, such as "Will next week's weather forecast impact any substations in the North West?", cannot go inside the single quotes of the example. Use double quotes and escape the inner ones: `--payload "{\"prompt\":\"Will next week's weather ...\"}"`.
- **Follow-up questions** need the same `--runtime-session-id`. A new ID starts a new conversation.
- **Answers vary** between runs because the agent writes its own queries, so wording and numbers can differ slightly from the examples above.

For a chat interface, run the local web UI in `src/frontend` with `AWS_REGION="$REGION"` and `AGENT_RUNTIME_ARN="$(stack_output AgentRuntimeArn)"` set (see [src/frontend/README.md](src/frontend/README.md)).

### 8. Query the Graph Directly (optional)

```bash
python src/query_examples.py \
  --graph-id "${NEPTUNE_GRAPH_ID}" \
  --region "$REGION" \
  --query properties-by-city \
  --city Manchester
```

The caller needs `neptune-graph:ExecuteQuery` permission for the graph. The
example script uses the Neptune Analytics API over AWS SDK authentication; it
does not open a direct database connection.

## MCP Tools

The project includes Lambda function tools for agent integration:

### 1. PSR Lookup Tool (`lambda_psr_lookup_tool`)
Queries synthetic Priority Services Register-style data by UPRN or MPAN. It demonstrates how an agent can use vulnerability and support indicators; it must not be connected to live customer information without an appropriate security and privacy review.

#### Handling Real PSR Data

Do not connect this sample to live PSR data. Such data can identify vulnerability
or support needs and may include special-category personal data. Before a real
deployment, obtain privacy and legal review, assess UK GDPR obligations
including an appropriate lawful basis and, where applicable, special-category
condition, and implement data minimisation, least-privilege access, encryption,
audit logging, retention controls, and incident processes.

### 2. Postcode to Lat/Long Tool (`lambda-postcode-to-geo-info`)
Converts UK postcodes to geographic coordinates using the [postcodes.io API](https://postcodes.io/). Returns latitude, longitude, region, and parliamentary constituency information.

### 3. Weather Forecast Tool (`lambda-get-forecast-for-latlong`)
Retrieves 7-day weather forecasts for given coordinates using the [Open-Meteo API](https://open-meteo.com/). Identifies significant precipitation events (≥2mm/hour) and high winds (≥40 km/h) critical for network operations planning.

Review the [Open-Meteo terms of use](https://open-meteo.com/en/terms) before commercial or production use. Availability, service limits, and any third-party terms are outside this repository and may change.

### 4. Workforce Router Tool (`lambda_workforce_router`)
Routes workforce dispatch requests and manages field engineer assignments for network maintenance and emergency response.

## Project Structure

```
.
├── agentcore/                         # Gateway, MCP runtime, and operations agent
├── documents/                         # Setup, integration, and graph-schema guides
├── neptune_csv/                       # Sample Neptune Analytics import data
├── psr_register/                      # Synthetic PSR-style data
├── src/
│   ├── frontend/                      # Local Flask demonstration UI
│   ├── lambda-*/                      # Lambda tool implementations
│   ├── workforce_db/                  # Synthetic workforce database assets
│   ├── generate_network_data.py       # Generate synthetic network data
│   ├── export_network_to_csv.py       # Export CSV import data
│   └── query_examples.py              # Parameterized openCypher examples
├── template.yaml                      # SAM template
├── requirements.txt                   # Root Python dependencies
└── README.md                          # This file
```

## Data Model

### Vertex Types

- **GridSupplyPoint**: Connection to transmission system (132kV/275kV)
- **PrimarySubstation**: Steps down to primary distribution (33kV/11kV)
- **SecondarySubstation**: Steps down to low voltage (230V/400V)
- **Property**: End consumer (residential/commercial/industrial)
- **ProtectionDevice**: Circuit breakers and fuses

### Edge Types

- **FEEDS**: GridSupplyPoint → PrimarySubstation
- **SUPPLIES**: PrimarySubstation → SecondarySubstation (ring/mesh topology)
- **CONNECTS**: SecondarySubstation → Property
- **PROTECTS**: ProtectionDevice → Substation

### Key Properties

**Property Identifiers**:
- UPRN: 12-digit Unique Property Reference Number
- MPAN: 21-digit Meter Point Administration Number

**Network Attributes**:
- Voltage levels (kV)
- Capacity (MVA/kVA)
- Cable specifications
- Geographic coordinates
- Company ownership (Unicorn Energy Networks for assets, Unicorn Power for supply)

## Query Examples

### openCypher (Recommended for AI Agents)

```cypher
-- Find all properties in Manchester with smart meters
MATCH (p:Property)
WHERE p.address_city = 'Manchester'
  AND p.has_smart_meter = true
RETURN p

-- Calculate total load on a substation
MATCH (ss:SecondarySubstation)-[:CONNECTS]->(p:Property)
WHERE id(ss) = 'SS001'
RETURN id(ss) AS substation, SUM(p.peak_demand_kw) AS total_load_kw

-- Find path from grid to a specific property
MATCH path = (gsp:GridSupplyPoint)-[*]->(p:Property {uprn: '100012345678'})
RETURN path
LIMIT 1

-- Find all properties supplied by Unicorn Power in M1 postcode
MATCH (p:Property)
WHERE p.supplier = 'Unicorn Power'
  AND p.postcode STARTS WITH 'M1'
RETURN p
```

## AI Agent Integration

The system is designed for AI agent interaction using openCypher:

### Graph Schema for LLM Context

```
Vertices: GridSupplyPoint, PrimarySubstation, SecondarySubstation, Property, ProtectionDevice
Edges: FEEDS, SUPPLIES, CONNECTS, PROTECTS

Companies:
- Unicorn Energy Networks: DNO (owns network infrastructure)
- Unicorn Power: Retailer (supplies electricity to customers)

Geography: North West England
Cities: Manchester, Liverpool, Preston, Chester, Carlisle, Blackpool, Bolton, Warrington
Postcodes: M (Manchester), L (Liverpool), PR (Preston), CH (Chester), CA (Carlisle), FY (Blackpool), BL (Bolton), WA (Warrington)
```

### Natural Language Query Examples

- "Show me all houses in Manchester connected to substation SS001"
- "What's the total electricity demand on substation SS001?"
- "Find the path from the grid to property with UPRN 100012345678"
- "Which properties in Liverpool have smart meters?"
- "Show all properties supplied by Unicorn Power in the M1 postcode area"

## Documentation

- **[NEPTUNE_ANALYTICS_SETUP.md](documents/NEPTUNE_ANALYTICS_SETUP.md)**: Complete Neptune Analytics setup guide
- **[AI_AGENT_INTEGRATION.md](documents/AI_AGENT_INTEGRATION.md)**: AI agent integration guide with query examples
- **[QUICK_START.md](documents/QUICK_START.md)**: Deployment walkthrough
- **[graph_schema.md](documents/graph_schema.md)**: Graph model reference

## Development

### Prerequisites

- AWS CLI configured with credentials
- Python 3.13 virtual environment
- AWS account with Neptune Analytics permissions
- S3 bucket for CSV file storage

### Python Dependencies

```bash
pip install -r requirements.txt
```

### Environment Variables

```bash
export AWS_REGION=us-east-1
export NEPTUNE_GRAPH_ID=<your-neptune-analytics-graph-id>
```

## Cost Estimate

**Neptune Analytics** (Pay-per-query):
- **Graph Storage**: ~$0.10/GB/month (~$1-5/month for this dataset)
- **Query Compute**: ~$0.10 per million graph traversals
- **S3 Storage**: ~$0.023/GB/month for CSV files (~$0.10/month)
- **Data Transfer**: Minimal for demo usage

**Estimated Monthly Cost**: ~$1-10/month depending on query volume

**Cost Comparison vs Neptune Database:**
- Neptune Database Cluster: ~$62-250/month (always-on)
- Neptune Analytics: ~$1-10/month (pay-per-query)
- **Savings**: 85-95% for demo/development workloads

**Cost Optimization Tips:**
- Delete graph when not in use (no ongoing charges)
- Use S3 Intelligent-Tiering for CSV files
- Query efficiently with filters and limits

## Network Topology

The network implements ring/mesh topology for redundancy:

```
GSP (275kV) → Primary Substations (33kV/11kV) → Secondary Substations (230V/400V) → Properties
     ↓              ↓ ↑ (ring topology)              ↓ ↑ (backup feeders)
  Backup      Alternative Paths                  Redundant Supply
```

## Testing

```bash
# Validate the generated synthetic network data
python src/tests/test_data_generator.py

# Run mocked openCypher query unit tests
PYTHONPATH=src python src/tests/test_basic_queries.py

# Run the AgentCore Gateway architecture regression test
(cd agentcore/network_operations_agent && uv run pytest src/tests/test_gateway_architecture.py)
```

## Monitoring

Neptune Analytics metrics in CloudWatch:
- Query execution time
- Graph storage size
- Query throughput
- Error rates

## Teardown

`teardown.py` deletes everything the steps above create, for one environment in one region. It needs only `boto3` and the credentials you deployed with.

```bash
# 1. See what would be deleted. Nothing is changed.
python teardown.py --region us-east-1 --dry-run

# 2. Delete it. You are asked to type the region to confirm (or pass --yes).
python teardown.py --region us-east-1
```

It deletes, in order: the Neptune Analytics graph (deletion protection is switched off first, and no snapshot is taken), the SAM stack (which removes the AgentCore runtimes, Gateway, Cognito user pool, Lambda functions, workforce database and IAM roles), and the resources the stack retains: both S3 buckets including all versions and the packaged runtime code, the KMS key, which AWS deletes after the minimum 7 day waiting period, and the Lambda and AgentCore runtime log groups. The script can be run again if a step fails or times out.

Options: `--stack-name` (default `nw-england-network`), `--graph-id` (default `$NEPTUNE_GRAPH_ID`, else a graph named `nw-england-electricity-network`), and `--env prod` with `--force`.

Earlier versions of this sample deployed the AgentCore resources with the AgentCore starter toolkit instead of the SAM template. To remove a deployment made that way, add `--legacy-toolkit`, which also deletes the runtimes, Gateway, Cognito user pool, ECR repositories, CodeBuild projects and IAM roles those scripts created.

Not deleted, because other deployments may use them: the `aws-sam-cli-managed-default` stack, which holds SAM's artifact bucket.

## Support

For issues or questions:
1. Check [NEPTUNE_ANALYTICS_SETUP.md](documents/NEPTUNE_ANALYTICS_SETUP.md) troubleshooting section
2. Review Neptune Analytics documentation
3. Verify CSV format and S3 permissions
4. Check CloudWatch logs for import/query errors

## Third-Party Notices

This repository uses AWS services, third-party Python packages, and external APIs that are provided under their own terms and licenses. Review the dependency declarations in `requirements.txt`, the AgentCore `pyproject.toml`, and the relevant upstream notices before redistribution or production use.

- [AWS Service Terms](https://aws.amazon.com/service-terms/)
- [Open-Meteo Terms of Use](https://open-meteo.com/en/terms)
- [postcodes.io](https://postcodes.io/)
- [AWS Labs Neptune MCP Server](https://github.com/awslabs/mcp/tree/main/src/amazon-neptune-mcp-server)

## References

- [AWS Neptune Analytics Documentation](https://docs.aws.amazon.com/neptune-analytics/)
- [openCypher Documentation](https://opencypher.org/)
- [Neptune Analytics CSV Format](https://docs.aws.amazon.com/neptune-analytics/latest/userguide/csv-format.html)
- [UK Electricity Distribution Standards](https://www.energynetworks.org/)
- [Amazon Bedrock AgentCore](https://docs.aws.amazon.com/bedrock/)

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

## License

This library is licensed under the MIT-0 License. See the LICENSE file.
