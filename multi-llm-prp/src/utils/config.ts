import dotenv from 'dotenv';
import { z } from 'zod';
import path from 'path';
import fs from 'fs';

dotenv.config();

const ConfigSchema = z.object({
  providers: z.object({
    openai: z.object({
      apiKey: z.string().optional(),
      models: z.array(z.string()).default(['gpt-4-turbo-preview', 'gpt-3.5-turbo'])
    }).optional(),
    anthropic: z.object({
      apiKey: z.string().optional(),
      models: z.array(z.string()).default(['claude-3-opus-20240229', 'claude-3-sonnet-20240229'])
    }).optional(),
    google: z.object({
      apiKey: z.string().optional(),
      models: z.array(z.string()).default(['gemini-pro'])
    }).optional()
  }),
  defaults: z.object({
    model: z.string().default('claude-3-opus-20240229'),
    maxRetries: z.number().default(3),
    timeout: z.number().default(30000),
    temperature: z.number().default(0.7),
    maxTokens: z.number().default(2000)
  }),
  prp: z.object({
    validationEnabled: z.boolean().default(true),
    autoEnhance: z.boolean().default(true),
    contextDepth: z.number().default(3),
    directory: z.string().default('./docs/prps')
  }),
  logging: z.object({
    level: z.enum(['error', 'warn', 'info', 'debug']).default('info'),
    directory: z.string().default('./logs')
  }),
  orchestration: z.object({
    maxConcurrency: z.number().default(3),
    taskTimeout: z.number().default(60000)
  })
});

export type Config = z.infer<typeof ConfigSchema>;

class ConfigManager {
  private config: Config;

  constructor() {
    this.config = this.loadConfig();
  }

  private loadConfig(): Config {
    // Load from environment variables
    const envConfig = {
      providers: {
        openai: process.env.OPENAI_API_KEY ? {
          apiKey: process.env.OPENAI_API_KEY,
          models: ['gpt-4-turbo-preview', 'gpt-3.5-turbo']
        } : undefined,
        anthropic: process.env.ANTHROPIC_API_KEY ? {
          apiKey: process.env.ANTHROPIC_API_KEY,
          models: ['claude-3-opus-20240229', 'claude-3-sonnet-20240229']
        } : undefined,
        google: process.env.GOOGLE_AI_API_KEY ? {
          apiKey: process.env.GOOGLE_AI_API_KEY,
          models: ['gemini-pro']
        } : undefined
      },
      defaults: {
        model: process.env.DEFAULT_MODEL || 'claude-3-opus-20240229',
        maxRetries: parseInt(process.env.MAX_RETRIES || '3'),
        timeout: parseInt(process.env.TIMEOUT_MS || '30000'),
        temperature: parseFloat(process.env.TEMPERATURE || '0.7'),
        maxTokens: parseInt(process.env.MAX_TOKENS || '2000')
      },
      prp: {
        validationEnabled: process.env.PRP_VALIDATION_ENABLED === 'true',
        autoEnhance: process.env.PRP_AUTO_ENHANCE === 'true',
        contextDepth: parseInt(process.env.PRP_CONTEXT_DEPTH || '3'),
        directory: process.env.PRP_DIRECTORY || './docs/prps'
      },
      logging: {
        level: (process.env.LOG_LEVEL || 'info') as any,
        directory: process.env.LOG_DIRECTORY || './logs'
      },
      orchestration: {
        maxConcurrency: parseInt(process.env.MAX_CONCURRENCY || '3'),
        taskTimeout: parseInt(process.env.TASK_TIMEOUT || '60000')
      }
    };

    // Try to load config file
    const configPath = path.join(process.cwd(), 'config', 'config.json');
    if (fs.existsSync(configPath)) {
      try {
        const fileConfig = JSON.parse(fs.readFileSync(configPath, 'utf-8'));
        Object.assign(envConfig, fileConfig);
      } catch (error) {
        console.warn('Failed to load config file:', error);
      }
    }

    return ConfigSchema.parse(envConfig);
  }

  getConfig(): Config {
    return this.config;
  }

  updateConfig(updates: Partial<Config>): void {
    this.config = ConfigSchema.parse({ ...this.config, ...updates });
  }

  saveConfig(filePath?: string): void {
    const configPath = filePath || path.join(process.cwd(), 'config', 'config.json');
    fs.writeFileSync(configPath, JSON.stringify(this.config, null, 2));
  }

  getProviderConfig(provider: string) {
    const providers = this.config.providers as any;
    return providers[provider.toLowerCase()];
  }

  isProviderConfigured(provider: string): boolean {
    const config = this.getProviderConfig(provider);
    return config?.apiKey !== undefined;
  }
}

export const configManager = new ConfigManager();
export default configManager;