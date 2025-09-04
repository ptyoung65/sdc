import { Agent } from './Agent.js';
import { AgentConfig, PRP, Task, TaskStatus, ExecutionContext } from '../core/types.js';
import PQueue from 'p-queue';
import { Logger } from 'winston';
import { createLogger } from '../utils/logger.js';

export class Orchestrator {
  private agents: Map<string, Agent> = new Map();
  private taskQueue: PQueue;
  private logger: Logger;
  private currentContext: ExecutionContext | null = null;

  constructor(concurrency: number = 3) {
    this.taskQueue = new PQueue({ concurrency });
    this.logger = createLogger('Orchestrator');
  }

  registerAgent(config: AgentConfig): void {
    const agent = new Agent(config);
    this.agents.set(config.id, agent);
    this.logger.info(`Registered agent: ${config.id} with role: ${config.role}`);
  }

  async executePRP(prp: PRP, agentConfigs: AgentConfig[]): Promise<ExecutionContext> {
    this.logger.info(`Starting execution of PRP: ${prp.id}`);
    
    // Register all agents
    for (const config of agentConfigs) {
      this.registerAgent(config);
    }

    // Initialize execution context
    this.currentContext = {
      prp,
      agents: agentConfigs,
      environment: {},
      history: []
    };

    // Convert PRP tasks to executable tasks
    const tasks = this.createTasksFromPRP(prp);
    
    // Sort tasks by dependencies
    const sortedTasks = this.topologicalSort(tasks);
    
    // Execute tasks
    await this.executeTasks(sortedTasks, prp);
    
    this.logger.info(`Completed execution of PRP: ${prp.id}`);
    return this.currentContext;
  }

  private createTasksFromPRP(prp: PRP): Task[] {
    return prp.implementation.tasks.map(t => ({
      id: t.id,
      description: t.description,
      status: TaskStatus.PENDING,
      dependencies: t.dependencies || []
    }));
  }

  private topologicalSort(tasks: Task[]): Task[] {
    const sorted: Task[] = [];
    const visited = new Set<string>();
    const visiting = new Set<string>();
    const taskMap = new Map(tasks.map(t => [t.id, t]));

    const visit = (taskId: string) => {
      if (visited.has(taskId)) return;
      if (visiting.has(taskId)) {
        throw new Error(`Circular dependency detected involving task: ${taskId}`);
      }

      visiting.add(taskId);
      const task = taskMap.get(taskId);
      
      if (task?.dependencies) {
        for (const dep of task.dependencies) {
          if (taskMap.has(dep)) {
            visit(dep);
          }
        }
      }

      visiting.delete(taskId);
      visited.add(taskId);
      if (task) sorted.push(task);
    };

    for (const task of tasks) {
      visit(task.id);
    }

    return sorted.reverse();
  }

  private async executeTasks(tasks: Task[], prp: PRP): Promise<void> {
    const completedTasks = new Set<string>();

    for (const task of tasks) {
      // Check if dependencies are completed
      const dependenciesMet = !task.dependencies || 
        task.dependencies.every(dep => completedTasks.has(dep));

      if (!dependenciesMet) {
        task.status = TaskStatus.SKIPPED;
        this.logger.warn(`Skipping task ${task.id} due to unmet dependencies`);
        continue;
      }

      // Assign task to best agent
      const agent = this.selectAgentForTask(task);
      if (!agent) {
        task.status = TaskStatus.FAILED;
        this.logger.error(`No suitable agent found for task ${task.id}`);
        continue;
      }

      task.assignedAgent = agent.getId();
      task.status = TaskStatus.IN_PROGRESS;

      // Execute task
      await this.taskQueue.add(async () => {
        try {
          const step = await agent.execute(task, prp);
          this.currentContext!.history.push(step);
          completedTasks.add(task.id);
        } catch (error) {
          this.logger.error(`Task ${task.id} failed:`, error);
          task.status = TaskStatus.FAILED;
        }
      });
    }

    await this.taskQueue.onIdle();
  }

  private selectAgentForTask(task: Task): Agent | null {
    // Simple selection based on task description keywords
    // In a real system, this would be more sophisticated
    const taskKeywords = task.description.toLowerCase();
    
    for (const [_, agent] of this.agents) {
      const capabilities = agent.getCapabilities().map(c => c.toLowerCase());
      
      if (capabilities.some(cap => taskKeywords.includes(cap))) {
        return agent;
      }
    }

    // Return first available agent if no specific match
    return this.agents.values().next().value || null;
  }

  async parallelExecute(
    tasks: Task[], 
    prp: PRP, 
    maxConcurrency: number = 5
  ): Promise<void> {
    const queue = new PQueue({ concurrency: maxConcurrency });
    
    const taskPromises = tasks.map(task => 
      queue.add(async () => {
        const agent = this.selectAgentForTask(task);
        if (agent) {
          await agent.execute(task, prp);
        }
      })
    );

    await Promise.all(taskPromises);
  }

  getAgents(): Agent[] {
    return Array.from(this.agents.values());
  }

  getAgent(id: string): Agent | undefined {
    return this.agents.get(id);
  }

  getCurrentContext(): ExecutionContext | null {
    return this.currentContext;
  }
}