import { GoogleGenerativeAI } from '@google/generative-ai';
import { BaseProvider } from './BaseProvider.js';
import { LLMProvider, LLMResponse } from '../core/types.js';

export class GoogleAIProvider extends BaseProvider {
  private client: GoogleGenerativeAI;
  
  constructor(config: LLMProvider) {
    super(config);
    this.client = new GoogleGenerativeAI(config.apiKey);
  }

  async generateCompletion(
    prompt: string,
    systemPrompt?: string,
    options?: Record<string, any>
  ): Promise<LLMResponse> {
    try {
      const model = this.client.getGenerativeModel({ 
        model: this.config.model 
      });
      
      const fullPrompt = systemPrompt 
        ? `${systemPrompt}\n\n${prompt}` 
        : prompt;
      
      const result = await model.generateContent({
        contents: [{
          role: 'user',
          parts: [{ text: fullPrompt }]
        }],
        generationConfig: {
          maxOutputTokens: this.config.maxTokens || 2000,
          temperature: this.config.temperature || 0.7,
          topP: this.config.topP || 1,
          ...options?.generationConfig
        }
      });

      const response = await result.response;
      const content = response.text();

      return {
        content,
        model: this.config.model,
        provider: this.config.name,
        usage: response.usageMetadata ? {
          promptTokens: response.usageMetadata.promptTokenCount || 0,
          completionTokens: response.usageMetadata.candidatesTokenCount || 0,
          totalTokens: response.usageMetadata.totalTokenCount || 0
        } : undefined,
        metadata: {
          finishReason: response.candidates?.[0]?.finishReason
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
      const model = this.client.getGenerativeModel({ 
        model: this.config.model 
      });
      
      const fullPrompt = systemPrompt 
        ? `${systemPrompt}\n\n${prompt}` 
        : prompt;
      
      const result = await model.generateContentStream({
        contents: [{
          role: 'user',
          parts: [{ text: fullPrompt }]
        }],
        generationConfig: {
          maxOutputTokens: this.config.maxTokens || 2000,
          temperature: this.config.temperature || 0.7,
          ...options?.generationConfig
        }
      });

      for await (const chunk of result.stream) {
        const text = chunk.text();
        if (text) {
          yield text;
        }
      }
    } catch (error) {
      throw this.handleError(error);
    }
  }

  async validateConnection(): Promise<boolean> {
    try {
      const model = this.client.getGenerativeModel({ 
        model: this.config.model 
      });
      await model.generateContent('Test');
      return true;
    } catch (error) {
      console.error('Google AI connection validation failed:', error);
      return false;
    }
  }
}