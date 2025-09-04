import { z } from 'zod';

export const PRPSchema = z.object({
  id: z.string(),
  version: z.string(),
  goal: z.object({
    description: z.string(),
    businessValue: z.string(),
    userImpact: z.string(),
    successCriteria: z.array(z.string())
  }),
  context: z.object({
    documentation: z.array(z.object({
      source: z.string(),
      content: z.string(),
      relevance: z.string()
    })),
    codePatterns: z.array(z.object({
      pattern: z.string(),
      example: z.string(),
      usage: z.string()
    })),
    technicalConstraints: z.array(z.string()),
    gotchas: z.array(z.object({
      issue: z.string(),
      solution: z.string()
    }))
  }),
  implementation: z.object({
    tasks: z.array(z.object({
      id: z.string(),
      description: z.string(),
      dependencies: z.array(z.string()).optional(),
      validation: z.string()
    })),
    pseudocode: z.string().optional(),
    specifications: z.object({
      inputs: z.array(z.any()),
      outputs: z.array(z.any()),
      performance: z.record(z.string())
    })
  }),
  validation: z.object({
    syntaxChecks: z.array(z.string()),
    unitTests: z.array(z.object({
      name: z.string(),
      input: z.any(),
      expectedOutput: z.any()
    })),
    integrationTests: z.array(z.object({
      name: z.string(),
      scenario: z.string(),
      expectedBehavior: z.string()
    }))
  }),
  metadata: z.object({
    createdAt: z.string(),
    updatedAt: z.string(),
    author: z.string(),
    tags: z.array(z.string()),
    priority: z.enum(['low', 'medium', 'high', 'critical'])
  })
});

export type PRP = z.infer<typeof PRPSchema>;

export interface LLMProvider {
  name: string;
  model: string;
  apiKey: string;
  endpoint?: string;
  maxTokens?: number;
  temperature?: number;
  topP?: number;
}

export interface AgentConfig {
  id: string;
  name: string;
  role: string;
  capabilities: string[];
  provider: LLMProvider;
  systemPrompt?: string;
  maxRetries?: number;
  timeout?: number;
}

export interface ExecutionContext {
  prp: PRP;
  agents: AgentConfig[];
  environment: Record<string, any>;
  history: ExecutionStep[];
}

export interface ExecutionStep {
  agentId: string;
  action: string;
  input: any;
  output: any;
  timestamp: number;
  duration: number;
  success: boolean;
  error?: string;
}

export interface PRPValidationResult {
  valid: boolean;
  errors: string[];
  warnings: string[];
  suggestions: string[];
}

export interface LLMResponse {
  content: string;
  model: string;
  provider: string;
  usage?: {
    promptTokens: number;
    completionTokens: number;
    totalTokens: number;
  };
  metadata?: Record<string, any>;
}

export enum TaskStatus {
  PENDING = 'pending',
  IN_PROGRESS = 'in_progress',
  COMPLETED = 'completed',
  FAILED = 'failed',
  SKIPPED = 'skipped'
}

export interface Task {
  id: string;
  description: string;
  status: TaskStatus;
  assignedAgent?: string;
  result?: any;
  error?: Error;
  startTime?: number;
  endTime?: number;
  dependencies?: string[];
}