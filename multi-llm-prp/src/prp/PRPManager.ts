import { PRP, PRPSchema, PRPValidationResult } from '../core/types.js';
import * as fs from 'fs/promises';
import * as path from 'path';
import yaml from 'yaml';
import { z } from 'zod';

export class PRPManager {
  private prps: Map<string, PRP> = new Map();
  private prpDirectory: string;

  constructor(prpDirectory: string = './docs/prps') {
    this.prpDirectory = prpDirectory;
  }

  async initialize(): Promise<void> {
    try {
      await fs.access(this.prpDirectory);
    } catch {
      await fs.mkdir(this.prpDirectory, { recursive: true });
    }
    await this.loadAllPRPs();
  }

  async loadAllPRPs(): Promise<void> {
    const files = await fs.readdir(this.prpDirectory);
    const prpFiles = files.filter(f => f.endsWith('.yaml') || f.endsWith('.yml'));
    
    for (const file of prpFiles) {
      try {
        const prp = await this.loadPRP(path.join(this.prpDirectory, file));
        if (prp) {
          this.prps.set(prp.id, prp);
        }
      } catch (error) {
        console.error(`Failed to load PRP from ${file}:`, error);
      }
    }
  }

  async loadPRP(filePath: string): Promise<PRP | null> {
    try {
      const content = await fs.readFile(filePath, 'utf-8');
      const data = yaml.parse(content);
      const validated = PRPSchema.parse(data);
      return validated;
    } catch (error) {
      console.error(`Invalid PRP format in ${filePath}:`, error);
      return null;
    }
  }

  async savePRP(prp: PRP): Promise<void> {
    const validation = this.validatePRP(prp);
    if (!validation.valid) {
      throw new Error(`Invalid PRP: ${validation.errors.join(', ')}`);
    }
    
    const filePath = path.join(this.prpDirectory, `${prp.id}.yaml`);
    const content = yaml.stringify(prp);
    await fs.writeFile(filePath, content, 'utf-8');
    this.prps.set(prp.id, prp);
  }

  validatePRP(prp: any): PRPValidationResult {
    const result: PRPValidationResult = {
      valid: true,
      errors: [],
      warnings: [],
      suggestions: []
    };

    try {
      PRPSchema.parse(prp);
    } catch (error) {
      if (error instanceof z.ZodError) {
        result.valid = false;
        result.errors = error.errors.map(e => `${e.path.join('.')}: ${e.message}`);
      }
    }

    // Additional validation logic
    if (prp.implementation?.tasks?.length === 0) {
      result.warnings.push('No implementation tasks defined');
    }

    if (!prp.validation?.unitTests?.length) {
      result.warnings.push('No unit tests defined');
    }

    if (prp.context?.gotchas?.length > 5) {
      result.suggestions.push('Consider consolidating gotchas for clarity');
    }

    return result;
  }

  getPRP(id: string): PRP | undefined {
    return this.prps.get(id);
  }

  getAllPRPs(): PRP[] {
    return Array.from(this.prps.values());
  }

  async enhancePRP(prp: PRP, context: Record<string, any>): Promise<PRP> {
    // Enhance PRP with additional context
    const enhanced = { ...prp };
    
    // Add contextual information
    if (context.recentErrors) {
      enhanced.context.gotchas = [
        ...enhanced.context.gotchas,
        ...context.recentErrors.map((error: any) => ({
          issue: error.message,
          solution: error.solution || 'Investigate further'
        }))
      ];
    }

    // Update metadata
    enhanced.metadata.updatedAt = new Date().toISOString();
    
    return enhanced;
  }

  async generatePRPFromRequirements(requirements: string): Promise<PRP> {
    // This would typically use an LLM to generate a PRP
    // For now, returning a template
    const prp: PRP = {
      id: `prp_${Date.now()}`,
      version: '1.0.0',
      goal: {
        description: requirements,
        businessValue: 'To be defined',
        userImpact: 'To be defined',
        successCriteria: []
      },
      context: {
        documentation: [],
        codePatterns: [],
        technicalConstraints: [],
        gotchas: []
      },
      implementation: {
        tasks: [],
        specifications: {
          inputs: [],
          outputs: [],
          performance: {}
        }
      },
      validation: {
        syntaxChecks: [],
        unitTests: [],
        integrationTests: []
      },
      metadata: {
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
        author: 'system',
        tags: [],
        priority: 'medium'
      }
    };
    
    return prp;
  }
}