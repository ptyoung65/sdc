import winston from 'winston';
import path from 'path';

const logDir = process.env.LOG_DIR || './logs';

export function createLogger(component: string): winston.Logger {
  return winston.createLogger({
    level: process.env.LOG_LEVEL || 'info',
    format: winston.format.combine(
      winston.format.timestamp(),
      winston.format.errors({ stack: true }),
      winston.format.splat(),
      winston.format.json()
    ),
    defaultMeta: { component },
    transports: [
      new winston.transports.File({
        filename: path.join(logDir, 'error.log'),
        level: 'error'
      }),
      new winston.transports.File({
        filename: path.join(logDir, 'combined.log')
      })
    ]
  });
}

// Add console transport in development
if (process.env.NODE_ENV !== 'production') {
  const consoleFormat = winston.format.combine(
    winston.format.colorize(),
    winston.format.simple(),
    winston.format.printf(({ level, message, component, timestamp }) => {
      return `${timestamp} [${component}] ${level}: ${message}`;
    })
  );

  winston.loggers.add('default', {
    format: consoleFormat,
    transports: [new winston.transports.Console()]
  });
}