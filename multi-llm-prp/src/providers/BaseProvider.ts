import { LLMProvider, LLMResponse } from '../core/types.js';

export abstract class BaseProvider {
  protected config: LLMProvider;
  
  constructor(config: LLMProvider) {
    this.config = config;
  }

  abstract generateCompletion(
    prompt: string,
    systemPrompt?: string,
    options?: Record<string, any>
  ): Promise<LLMResponse>;

  abstract streamCompletion(
    prompt: string,
    systemPrompt?: string,
    options?: Record<string, any>
  ): AsyncGenerator<string, void, unknown>;

  abstract validateConnection(): Promise<boolean>;

  getProviderName(): string {
    return this.config.name;
  }

  getModelName(): string {
    return this.config.model;
  }

  protected buildMessages(prompt: string, systemPrompt?: string): any[] {
    const messages = [];
    
    if (systemPrompt) {
      messages.push({
        role: 'system',
        content: systemPrompt
      });
    }
    
    messages.push({
      role: 'user',
      content: prompt
    });
    
    return messages;
  }

  protected handleError(error: any): Error {
    if (error.response?.data?.error) {
      return new Error(`${this.config.name} API Error: ${error.response.data.error.message}`);
    }
    return new Error(`${this.config.name} Provider Error: ${error.message}`);
  }
}