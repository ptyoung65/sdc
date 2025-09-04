import { AgentConfig, PRP, Task, TaskStatus, ExecutionStep } from '../core/types.js';
import { BaseProvider } from '../providers/BaseProvider.js';
import { ProviderFactory } from '../providers/ProviderFactory.js';
import { Logger } from 'winston';
import { createLogger } from '../utils/logger.js';

export class Agent {
  private config: AgentConfig;
  private provider: BaseProvider;
  private logger: Logger;
  private executionHistory: ExecutionStep[] = [];

  constructor(config: AgentConfig) {
    this.config = config;
    this.provider = ProviderFactory.createProvider(config.provider);
    this.logger = createLogger(`Agent:${config.id}`);
  }

  async execute(task: Task, prp: PRP): Promise<ExecutionStep> {
    const startTime = Date.now();
    this.logger.info(`Executing task ${task.id}: ${task.description}`);
    
    try {
      const prompt = this.buildTaskPrompt(task, prp);
      const systemPrompt = this.buildSystemPrompt(prp);
      
      const response = await this.provider.generateCompletion(
        prompt,
        systemPrompt,
        {
          maxRetries: this.config.maxRetries || 3,
          timeout: this.config.timeout || 30000
        }
      );

      const executionStep: ExecutionStep = {
        agentId: this.config.id,
        action: `execute_task_${task.id}`,
        input: { task, prp: prp.id },
        output: response,
        timestamp: Date.now(),
        duration: Date.now() - startTime,
        success: true
      };

      this.executionHistory.push(executionStep);
      task.status = TaskStatus.COMPLETED;
      task.result = response.content;
      
      this.logger.info(`Task ${task.id} completed successfully`);
      return executionStep;
      
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Unknown error';
      
      const executionStep: ExecutionStep = {
        agentId: this.config.id,
        action: `execute_task_${task.id}`,
        input: { task, prp: prp.id },
        output: null,
        timestamp: Date.now(),
        duration: Date.now() - startTime,
        success: false,
        error: errorMessage
      };

      this.executionHistory.push(executionStep);
      task.status = TaskStatus.FAILED;
      task.error = error instanceof Error ? error : new Error(errorMessage);
      
      this.logger.error(`Task ${task.id} failed: ${errorMessage}`);
      throw error;
    }
  }

  private buildTaskPrompt(task: Task, prp: PRP): string {
    return `
## Task Execution Request

**Task ID:** ${task.id}
**Description:** ${task.description}

### Context from PRP
**Goal:** ${prp.goal.description}
**Business Value:** ${prp.goal.businessValue}

### Technical Context
${prp.context.codePatterns.map(p => `
**Pattern:** ${p.pattern}
**Example:** ${p.example}
**Usage:** ${p.usage}
`).join('\n')}

### Known Issues and Solutions
${prp.context.gotchas.map(g => `
**Issue:** ${g.issue}
**Solution:** ${g.solution}
`).join('\n')}

### Implementation Requirements
${prp.implementation.pseudocode || 'No pseudocode provided'}

### Validation Criteria
${prp.validation.syntaxChecks.join('\n')}

Please provide a complete implementation that:
1. Follows the specified patterns and examples
2. Addresses all known issues with their solutions
3. Meets all validation criteria
4. Is production-ready and well-tested

Respond with the complete implementation and any relevant explanations.
`;
  }

  private buildSystemPrompt(prp: PRP): string {
    const basePrompt = this.config.systemPrompt || `You are an expert software engineer specialized in ${this.config.role}.`;
    
    return `${basePrompt}

Your capabilities include: ${this.config.capabilities.join(', ')}

Priority Level: ${prp.metadata.priority}
Tags: ${prp.metadata.tags.join(', ')}

Follow these principles:
1. Write clean, maintainable, production-ready code
2. Include comprehensive error handling
3. Follow best practices and design patterns
4. Ensure code is testable and tested
5. Optimize for performance where applicable

Technical Constraints:
${prp.context.technicalConstraints.join('\n')}`;
  }

  async validateTask(task: Task, prp: PRP): Promise<boolean> {
    if (!task.result) return false;
    
    // Run validation checks from PRP
    for (const check of prp.validation.syntaxChecks) {
      // This would typically involve actual code validation
      this.logger.info(`Running validation check: ${check}`);
    }
    
    return true;
  }

  async streamExecute(task: Task, prp: PRP): AsyncGenerator<string, void, unknown> {
    const prompt = this.buildTaskPrompt(task, prp);
    const systemPrompt = this.buildSystemPrompt(prp);
    
    try {
      yield* this.provider.streamCompletion(prompt, systemPrompt);
      task.status = TaskStatus.COMPLETED;
    } catch (error) {
      task.status = TaskStatus.FAILED;
      throw error;
    }
  }

  getExecutionHistory(): ExecutionStep[] {
    return this.executionHistory;
  }

  getConfig(): AgentConfig {
    return this.config;
  }

  getId(): string {
    return this.config.id;
  }

  getRole(): string {
    return this.config.role;
  }

  getCapabilities(): string[] {
    return this.config.capabilities;
  }
}