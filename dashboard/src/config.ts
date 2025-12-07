/**
 * CarbonCraft Frontend Configuration
 *
 * This module validates and exports configuration settings.
 * NO FALLBACK VALUES for critical configuration.
 *
 * IMPORTANT: The application will fail to start if required
 * environment variables are not set.
 */

// ===========================================
// Configuration Error
// ===========================================
class ConfigurationError extends Error {
  readonly missingVars: string[];
  readonly invalidVars: Record<string, string>;

  constructor(
    message: string,
    missingVars: string[] = [],
    invalidVars: Record<string, string> = {}
  ) {
    super(ConfigurationError.formatMessage(message, missingVars, invalidVars));
    this.name = 'ConfigurationError';
    this.missingVars = missingVars;
    this.invalidVars = invalidVars;
  }

  private static formatMessage(
    message: string,
    missingVars: string[],
    invalidVars: Record<string, string>
  ): string {
    const parts = [message];

    if (missingVars.length > 0) {
      parts.push('\n\nMissing required environment variables:');
      missingVars.forEach((v) => parts.push(`  - ${v}`));
    }

    if (Object.keys(invalidVars).length > 0) {
      parts.push('\n\nInvalid environment variables:');
      Object.entries(invalidVars).forEach(([key, reason]) => {
        parts.push(`  - ${key}: ${reason}`);
      });
    }

    parts.push('\n\nPlease set these variables in your .env file.');
    return parts.join('\n');
  }
}

// ===========================================
// Environment Detection
// ===========================================
type Environment = 'development' | 'staging' | 'production';

function detectEnvironment(): Environment {
  const mode = import.meta.env.MODE;
  const envVar = import.meta.env.VITE_ENVIRONMENT;

  if (envVar) {
    const normalized = envVar.toLowerCase();
    if (normalized === 'production' || normalized === 'staging' || normalized === 'development') {
      return normalized;
    }
  }

  // Fallback to Vite mode
  if (mode === 'production') return 'production';
  return 'development';
}

// ===========================================
// Configuration Validation
// ===========================================
interface ValidatedConfig {
  apiUrl: string;
  environment: Environment;
  isDevelopment: boolean;
  isProduction: boolean;
  isStaging: boolean;
}

function validateConfiguration(): ValidatedConfig {
  const environment = detectEnvironment();
  const isDevelopment = environment === 'development';
  const isProduction = environment === 'production';
  const isStaging = environment === 'staging';

  const missingVars: string[] = [];
  const invalidVars: Record<string, string> = {};

  // ===========================================
  // API URL Validation
  // ===========================================
  let apiUrl = import.meta.env.VITE_API_URL;

  if (!apiUrl) {
    // In development, we can provide a helpful default
    if (isDevelopment) {
      apiUrl = 'http://localhost:8000/admin';
      console.warn(
        '[Config] VITE_API_URL not set, using development default: http://localhost:8000/admin'
      );
    } else {
      // In production/staging, this is a REQUIRED variable
      missingVars.push('VITE_API_URL');
    }
  } else {
    // Validate URL format
    try {
      const url = new URL(apiUrl);

      // Warn if using localhost in production
      if (isProduction && (url.hostname === 'localhost' || url.hostname === '127.0.0.1')) {
        invalidVars['VITE_API_URL'] = 'Cannot use localhost in production';
      }

      // Warn if using HTTP in production
      if (isProduction && url.protocol === 'http:') {
        invalidVars['VITE_API_URL'] = 'Must use HTTPS in production';
      }
    } catch {
      invalidVars['VITE_API_URL'] = 'Invalid URL format';
    }
  }

  // ===========================================
  // Throw Error if Validation Failed
  // ===========================================
  if (missingVars.length > 0 || Object.keys(invalidVars).length > 0) {
    const error = new ConfigurationError(
      `Configuration validation failed for environment: ${environment.toUpperCase()}`,
      missingVars,
      invalidVars
    );

    // In development, log error but don't crash for better DX
    if (isDevelopment && missingVars.length === 0) {
      console.error('[Config] Configuration warnings:', error.message);
    } else if (!isDevelopment) {
      // In production/staging, this is fatal
      console.error(error.message);
      throw error;
    }
  }

  return {
    apiUrl: apiUrl || '',
    environment,
    isDevelopment,
    isProduction,
    isStaging,
  };
}

// ===========================================
// Export Validated Configuration
// ===========================================
export const config = validateConfiguration();

// Re-export for convenience
export const { apiUrl, environment, isDevelopment, isProduction, isStaging } = config;

// ===========================================
// Configuration Summary (for debugging)
// ===========================================
export function getConfigSummary(): Record<string, unknown> {
  return {
    environment: config.environment,
    apiUrl: config.apiUrl ? `${config.apiUrl.substring(0, 20)}...` : '(not set)',
    isDevelopment: config.isDevelopment,
    isProduction: config.isProduction,
  };
}

// Log configuration on load (development only)
if (config.isDevelopment) {
  console.log('[Config] Loaded configuration:', getConfigSummary());
}
