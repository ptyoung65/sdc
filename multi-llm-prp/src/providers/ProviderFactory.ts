import { BaseProvider } from './BaseProvider.js';
import { OpenAIProvider } from './OpenAIProvider.js';
import { AnthropicProvider } from './AnthropicProvider.js';
import { GoogleAIProvider } from './GoogleAIProvider.js';
import { LLMProvider } from '../core/types.js';

export class ProviderFactory {
  private static providers: Map<string, BaseProvider> = new Map();

  static createProvider(config: LLMProvider): BaseProvider {
    const key = `${config.name}-${config.model}`;
    
    if (this.providers.has(key)) {
      return this.providers.get(key)!;
    }

    let provider: BaseProvider;
    
    switch (config.name.toLowerCase()) {
      case 'openai':
      case 'azure-openai':
        provider = new OpenAIProvider(config);
        break;
      case 'anthropic':
      case 'claude':
        provider = new AnthropicProvider(config);
        break;
      case 'google':
      case 'gemini':
      case 'google-ai':
        provider = new GoogleAIProvider(config);
        break;
      default:
        throw new Error(`Unsupported provider: ${config.name}`);
    }

    this.providers.set(key, provider);
    return provider;
  }

  static async validateAllProviders(): Promise<Map<string, boolean>> {
    const results = new Map<string, boolean>();
    
    for (const [key, provider] of this.providers) {
      const isValid = await provider.validateConnection();
      results.set(key, isValid);
    }
    
    return results;
  }

  static clearCache(): void {
    this.providers.clear();
  }

  static getProvider(name: string, model: string): BaseProvider | undefined {
    return this.providers.get(`${name}-${model}`);
  }
}