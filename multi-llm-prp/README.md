# Multi-LLM PRP System

A multi-LLM orchestration system implementing the PRPs (Problem Refinement Prompts) methodology for agentic engineering.

## Overview

This project combines multiple Large Language Models (LLMs) with the PRP methodology to enable sophisticated, production-ready code generation through intelligent agent orchestration.

### Key Features

- **PRP-Based Development**: Implements Problem Refinement Prompts methodology for structured, context-aware code generation
- **Multi-LLM Support**: Integrates OpenAI, Anthropic, and Google AI providers
- **Agent Orchestration**: Intelligent task distribution across specialized agents
- **Validation Framework**: Comprehensive validation and testing mechanisms
- **Production-Ready**: Built with TypeScript, full error handling, and logging

## Architecture

```
multi-llm-prp/
├── src/
│   ├── core/          # Core types and interfaces
│   ├── agents/        # Agent and orchestrator implementation
│   ├── providers/     # LLM provider integrations
│   ├── prp/           # PRP management system
│   └── utils/         # Utilities (config, logging)
├── docs/prps/         # PRP document storage
├── examples/          # Sample PRPs
└── config/            # Configuration files
```

## Installation

```bash
# Clone the repository
git clone <repository-url>
cd multi-llm-prp

# Install dependencies
npm install

# Copy environment template
cp .env.example .env

# Configure your API keys in .env
```

## Configuration

Edit `.env` file with your API keys:

```env
OPENAI_API_KEY=your-openai-key
ANTHROPIC_API_KEY=your-anthropic-key
GOOGLE_AI_API_KEY=your-google-ai-key
```

## Usage

### Create a PRP

```bash
npm run dev -- create-prp "Build a REST API for user management" --name user-api --priority high
```

### Validate a PRP

```bash
npm run dev -- validate user-api
```

### Execute a PRP

```bash
npm run dev -- execute user-api --models claude-3-opus-20240229 gpt-4-turbo-preview
```

### List Available PRPs

```bash
npm run dev -- list
```

## PRP Structure

PRPs contain:
- **Goal**: What needs to be built and why
- **Context**: Documentation, patterns, constraints, and gotchas
- **Implementation**: Tasks, pseudocode, and specifications
- **Validation**: Tests and verification criteria

See `examples/sample-prp.yaml` for a complete example.

## Agent System

The system uses specialized agents:
- **Architect**: System design and architecture
- **Developer**: Implementation and coding
- **Tester**: Testing and validation
- **Reviewer**: Code review and optimization

## Development

```bash
# Run in development mode
npm run dev

# Build for production
npm run build

# Run tests
npm run test

# Lint code
npm run lint

# Type checking
npm run typecheck
```

## Advanced Features

### Custom Agent Configuration

Create custom agents by defining `AgentConfig`:

```typescript
{
  id: 'custom-agent',
  name: 'Custom Specialist',
  role: 'Specialized task handling',
  capabilities: ['specific', 'skills'],
  provider: { /* LLM config */ }
}
```

### PRP Enhancement

PRPs can be automatically enhanced with context:

```typescript
const enhanced = await prpManager.enhancePRP(prp, {
  recentErrors: [...],
  codebase: {...}
});
```

## Best Practices

1. **PRP Design**: Be comprehensive but concise in PRP definitions
2. **Agent Selection**: Match agent capabilities to task requirements
3. **Validation**: Always include thorough validation criteria
4. **Context**: Provide rich context including gotchas and solutions
5. **Testing**: Include unit and integration test specifications

## Troubleshooting

- **API Key Issues**: Verify keys are correctly set in `.env`
- **Model Availability**: Ensure requested models are accessible
- **Validation Errors**: Check PRP format matches schema
- **Execution Failures**: Review logs in `./logs` directory

## License

MIT

## Contributing

Contributions welcome! Please ensure:
- Code follows TypeScript best practices
- Tests are included for new features
- PRPs are validated before submission
- Documentation is updated as needed