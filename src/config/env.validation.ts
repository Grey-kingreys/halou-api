import { plainToInstance } from 'class-transformer';
import {
  IsIn,
  IsInt,
  IsNotEmpty,
  IsString,
  IsUrl,
  Matches,
  Max,
  MinLength,
  Min,
  validateSync,
} from 'class-validator';

const DURATION_PATTERN = /^\d+(ms|s|m|h|d|w|y)?$/;

/** Environment variables read by the API at startup. See .env.example. */
export class EnvironmentVariables {
  @IsIn(['development', 'test', 'production'])
  NODE_ENV: 'development' | 'test' | 'production' = 'development';

  @IsInt()
  @Min(1)
  @Max(65535)
  PORT: number = 3000;

  @IsUrl({ protocols: ['postgresql', 'postgres'], require_tld: false })
  DATABASE_URL: string;

  /** Comma separated list of origins allowed by CORS (web platform). */
  @IsString()
  @IsNotEmpty()
  CORS_ORIGIN: string;

  @IsString()
  @MinLength(32)
  JWT_SECRET: string;

  /** Duration understood by jsonwebtoken, for example 8h or 365d. */
  @Matches(DURATION_PATTERN)
  JWT_EXPIRES_IN: string;

  @Matches(DURATION_PATTERN)
  CONTRIBUTOR_JWT_EXPIRES_IN: string;

  @IsString()
  @IsNotEmpty()
  STORAGE_DIR: string;

  @IsUrl({ require_tld: false })
  STORAGE_PUBLIC_URL: string;
}

/**
 * Validates `process.env` when ConfigModule loads. Throws with the list of
 * missing or invalid variables so that the API never starts half configured.
 */
export function validateEnv(
  config: Record<string, unknown>,
): EnvironmentVariables {
  const validated = plainToInstance(EnvironmentVariables, config, {
    enableImplicitConversion: true,
  });
  const errors = validateSync(validated, { skipMissingProperties: false });
  if (errors.length > 0) {
    const details = errors
      .map(
        (error) =>
          `${error.property}: ${Object.values(error.constraints ?? {}).join(', ')}`,
      )
      .join('; ');
    throw new Error(`Invalid environment configuration: ${details}`);
  }
  return validated;
}
