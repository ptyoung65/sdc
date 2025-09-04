import OpenAI from 'openai';
import { BaseProvider } from './BaseProvider.js';
import { LLMProvider, LLMResponse } from '../core/types.js';

export class OpenAIProvider extends BaseProvider {
  private client: OpenAI;

  constructor(config: LLMProvider) {
    super(config);
    this.client = new OpenAI({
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
      const messages = this.buildMessages(prompt, systemPrompt);
      
      const completion = await this.client.chat.completions.create({
        model: this.config.model,
        messages,
        max_tokens: this.config.maxTokens || 2000,
        temperature: this.config.temperature || 0.7,
        top_p: this.config.topP || 1,
        ...options
      });

      return {
        content: completion.choices[0].message.content || '',
        model: this.config.model,
        provider: this.config.name,
        usage: completion.usage ? {
          promptTokens: completion.usage.prompt_tokens,
          completionTokens: completion.usage.completion_tokens,
          totalTokens: completion.usage.total_tokens
        } : undefined,
        metadata: {
          finishReason: completion.choices[0].finish_reason,
          id: completion.id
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
      const messages = this.buildMessages(prompt, systemPrompt);
      
      const stream = await this.client.chat.completions.create({
        model: this.config.model,
        messages,
        max_tokens: this.config.maxTokens || 2000,
        temperature: this.config.temperature || 0.7,
        stream: true,
        ...options
      });

      for await (const chunk of stream) {
        const content = chunk.choices[0]?.delta?.content;
        if (content) {
          yield content;
        }
      }
    } catch (error) {
      throw this.handleError(error);
    }
  }

  async validateConnection(): Promise<boolean> {
    try {
      const models = await this.client.models.list();
      return models.data.length > 0;
    } catch (error) {
      console.error('OpenAI connection validation failed:', error);
      return false;
    }
  }
}