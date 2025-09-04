import { Command } from 'commander';
import { PRPManager } from './prp/PRPManager.js';
import { Orchestrator } from './agents/Orchestrator.js';
import { configManager } from './utils/config.js';
import { createLogger } from './utils/logger.js';
import { AgentConfig, LLMProvider } from './core/types.js';

const logger = createLogger('Main');
const program = new Command();

program
  .name('multi-llm-prp')
  .description('Multi-LLM system with PRPs methodology')
  .version('1.0.0');

program
  .command('execute')
  .description('Execute a PRP with multi-LLM agents')
  .argument('<prp-id>', 'PRP ID to execute')
  .option('-m, --models <models...>', 'Specify models to use')
  .option('-c, --concurrency <number>', 'Max concurrent tasks', '3')
  .action(async (prpId, options) => {
    try {
      const prpManager = new PRPManager();
      await prpManager.initialize();
      
      const prp = prpManager.getPRP(prpId);
      if (!prp) {
        console.error(`PRP not found: ${prpId}`);
        process.exit(1);
      }

      const orchestrator = new Orchestrator(parseInt(options.concurrency));
      
      // Create agent configs from available providers
      const agentConfigs = createAgentConfigs(options.models);
      
      // Execute PRP
      const context = await orchestrator.executePRP(prp, agentConfigs);
      
      console.log('Execution completed successfully');
      console.log(`Total steps: ${context.history.length}`);
      console.log(`Success rate: ${
        (context.history.filter(h => h.success).length / context.history.length * 100).toFixed(2)
      }%`);
      
    } catch (error) {
      logger.error('Execution failed:', error);
      console.error('Execution failed:', error);
      process.exit(1);
    }
  });

program
  .command('create-prp')
  .description('Create a new PRP from requirements')
  .argument('<requirements>', 'Requirements description')
  .option('-n, --name <name>', 'PRP name')
  .option('-p, --priority <priority>', 'Priority level', 'medium')
  .action(async (requirements, options) => {
    try {
      const prpManager = new PRPManager();
      await prpManager.initialize();
      
      const prp = await prpManager.generatePRPFromRequirements(requirements);
      
      if (options.name) {
        prp.id = options.name;
      }
      prp.metadata.priority = options.priority as any;
      
      await prpManager.savePRP(prp);
      
      console.log(`PRP created successfully: ${prp.id}`);
      console.log(`Location: docs/prps/${prp.id}.yaml`);
      
    } catch (error) {
      logger.error('PRP creation failed:', error);
      console.error('PRP creation failed:', error);
      process.exit(1);
    }
  });

program
  .command('validate')
  .description('Validate a PRP')
  .argument('<prp-id>', 'PRP ID to validate')
  .action(async (prpId) => {
    try {
      const prpManager = new PRPManager();
      await prpManager.initialize();
      
      const prp = prpManager.getPRP(prpId);
      if (!prp) {
        console.error(`PRP not found: ${prpId}`);
        process.exit(1);
      }
      
      const validation = prpManager.validatePRP(prp);
      
      console.log('Validation Results:');
      console.log(`Valid: ${validation.valid}`);
      
      if (validation.errors.length > 0) {
        console.log('\nErrors:');
        validation.errors.forEach(e => console.log(`  - ${e}`));
      }
      
      if (validation.warnings.length > 0) {
        console.log('\nWarnings:');
        validation.warnings.forEach(w => console.log(`  - ${w}`));
      }
      
      if (validation.suggestions.length > 0) {
        console.log('\nSuggestions:');
        validation.suggestions.forEach(s => console.log(`  - ${s}`));
      }
      
    } catch (error) {
      logger.error('Validation failed:', error);
      console.error('Validation failed:', error);
      process.exit(1);
    }
  });

program
  .command('list')
  .description('List all available PRPs')
  .action(async () => {
    try {
      const prpManager = new PRPManager();
      await prpManager.initialize();
      
      const prps = prpManager.getAllPRPs();
      
      if (prps.length === 0) {
        console.log('No PRPs found');
        return;
      }
      
      console.log('Available PRPs:');
      prps.forEach(prp => {
        console.log(`  - ${prp.id} (v${prp.version})`);
        console.log(`    Goal: ${prp.goal.description}`);
        console.log(`    Priority: ${prp.metadata.priority}`);
        console.log(`    Tasks: ${prp.implementation.tasks.length}`);
        console.log('');
      });
      
    } catch (error) {
      logger.error('List failed:', error);
      console.error('List failed:', error);
      process.exit(1);
    }
  });

function createAgentConfigs(models?: string[]): AgentConfig[] {
  const config = configManager.getConfig();
  const configs: AgentConfig[] = [];
  
  // Default agent configurations
  const agentTemplates = [
    {
      id: 'architect',
      name: 'System Architect',
      role: 'System design and architecture',
      capabilities: ['architecture', 'design', 'patterns', 'structure']
    },
    {
      id: 'developer',
      name: 'Developer',
      role: 'Implementation and coding',
      capabilities: ['coding', 'implementation', 'development', 'programming']
    },
    {
      id: 'tester',
      name: 'Tester',
      role: 'Testing and validation',
      capabilities: ['testing', 'validation', 'quality', 'verification']
    },
    {
      id: 'reviewer',
      name: 'Code Reviewer',
      role: 'Code review and optimization',
      capabilities: ['review', 'optimization', 'refactoring', 'performance']
    }
  ];

  const availableModels = models || [config.defaults.model];
  
  for (let i = 0; i < agentTemplates.length; i++) {
    const template = agentTemplates[i];
    const modelName = availableModels[i % availableModels.length];
    const [provider, model] = parseModelName(modelName);
    
    const providerConfig = configManager.getProviderConfig(provider);
    if (!providerConfig?.apiKey) {
      logger.warn(`Skipping ${provider} - no API key configured`);
      continue;
    }

    const llmProvider: LLMProvider = {
      name: provider,
      model: model,
      apiKey: providerConfig.apiKey,
      maxTokens: config.defaults.maxTokens,
      temperature: config.defaults.temperature
    };

    configs.push({
      ...template,
      provider: llmProvider,
      maxRetries: config.defaults.maxRetries,
      timeout: config.defaults.timeout
    });
  }

  return configs;
}

function parseModelName(modelName: string): [string, string] {
  if (modelName.startsWith('gpt')) {
    return ['openai', modelName];
  } else if (modelName.startsWith('claude')) {
    return ['anthropic', modelName];
  } else if (modelName.startsWith('gemini')) {
    return ['google', modelName];
  }
  // Default fallback
  return ['openai', modelName];
}

program.parse();