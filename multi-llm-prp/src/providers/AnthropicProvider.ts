import Anthropic from '@anthropic-ai/sdk';
import { BaseProvider } from './BaseProvider.js';
import { LLMProvider, LLMResponse } from '../core/types.js';

export class AnthropicProvider extends BaseProvider {
  private client: Anthropic;

  constructor(config: LLMProvider) {
    super(config);
    this.client = new Anthropic({
      apiKey: config.apiKey,
      baseURL: config.endpoint
    });
  }

  async generateCompletion(
    prompt: string,
    systemPrompt?: string,
    options?: Record<string, any>
  ): Promise<LLMResponse> {
    try {
      const response = await this.client.messages.create({
        model: this.config.model,
        max_tokens: this.config.maxTokens || 2000,
        temperature: this.config.temperature || 0.7,
        system: systemPrompt,
        messages: [{
          role: 'user',
          content: prompt
        }],
        ...options
      });

      const content = response.content
        .filter(block => block.type === 'text')
        .map(block => (block as any).text)
        .join('\n');

      return {
        content,
        model: this.config.model,
        provider: this.config.name,
        usage: {
          promptTokens: response.usage.input_tokens,
          completionTokens: response.usage.output_tokens,
          totalTokens: response.usage.input_tokens + response.usage.output_tokens
        },
        metadata: {
          id: response.id,
          stopReason: response.stop_reason
        }
      };
    } catch (error) {
      throw this.handleError(error);
    }
  }

  async *streamCompletion(
    prompt: string,
    systemPrompt?: string,
    options?: Record<string, any>
  ): AsyncGenerator<string, void, unknown> {
    try {
      const stream = await this.client.messages.create({
        model: this.config.model,
        max_tokens: this.config.maxTokens || 2000,
        temperature: this.config.temperature || 0.7,
        system: systemPrompt,
        messages: [{
          role: 'user',
          content: prompt
        }],
        stream: true,
        ...options
      });

      for await (const event of stream) {
        if (event.type === 'content_block_delta' && 
            event.delta.type === 'text_delta') {
          yield event.delta.text;
        }
      }
    } catch (error) {
      throw this.handleError(error);
    }
  }

  async validateConnection(): Promise<boolean> {
    try {
      // Simple validation by attempting a minimal completion
      await this.client.messages.create({
        model: this.config.model,
        max_tokens: 10,
        messages: [{
          role: 'user',
          content: 'Hi'
        }]
      });
      return true;
    } catch (error) {
      console.error('Anthropic connection validation failed:', error);
      return false;
    }
  }
}