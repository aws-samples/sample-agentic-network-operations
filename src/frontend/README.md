# Network Operations Agent Web Interface

A web interface for querying the Network Operations AgentCore agent with real-time streaming responses.

## Features

- Real-time streaming responses from the agent
- Example queries from the demo scenarios in the sidebar
- Session management for conversation context
- Error handling and loading states

## Setup

1. Deploy the sample (see the Quick Start in the repository README).

2. Ensure your AWS credentials are configured:
```bash
aws configure
```

3. Set the AWS Region of the deployment and the agent runtime ARN (the `AgentRuntimeArn` stack output):
```bash
export AWS_REGION=us-east-1
export AGENT_RUNTIME_ARN=$(aws cloudformation describe-stacks --region "$AWS_REGION" \
  --stack-name nw-england-network \
  --query "Stacks[0].Outputs[?OutputKey=='AgentRuntimeArn'].OutputValue" --output text)
```

If `AGENT_RUNTIME_ARN` is not set, the app looks for a runtime named `netops_agent_*` in the Region.

## Running the Application

From this directory:

```bash
uv run --with flask==3.1.3 --with boto3==1.43.54 python app.py
```

The application will be available at: http://localhost:5000

## Usage

1. Open your browser to http://localhost:5000
2. Click an example query from the sidebar, or type your own question
3. Press Enter or click "Send"
4. Watch the agent's response stream in real-time

## Architecture

- **Backend**: Flask server with Server-Sent Events (SSE) for streaming
- **Frontend**: Vanilla JavaScript with EventSource API
- **AWS Integration**: Boto3 client for Bedrock AgentCore
- **Agent**: Network Operations Agent deployed to AgentCore Runtime
