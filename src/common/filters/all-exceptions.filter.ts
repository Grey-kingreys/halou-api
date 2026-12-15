import {
  ArgumentsHost,
  Catch,
  ExceptionFilter,
  HttpException,
  HttpStatus,
  Logger,
} from '@nestjs/common';
import { Request, Response } from 'express';
import { Prisma } from '../../generated/prisma/client';
import { ErrorResponseDto } from '../types/error-response.dto';

/** Prisma error codes mapped to an HTTP error instead of a 500. */
const PRISMA_ERRORS: Record<string, { status: HttpStatus; cause: string }> = {
  P2002: { status: HttpStatus.CONFLICT, cause: 'unique constraint failed' },
  P2003: {
    status: HttpStatus.CONFLICT,
    cause: 'foreign key constraint failed (the row is referenced or missing)',
  },
  P2025: { status: HttpStatus.NOT_FOUND, cause: 'record not found' },
};

/**
 * Global filter: every error leaves the API as
 * `{ statusCode, error, message, path, timestamp }`.
 */
@Catch()
export class AllExceptionsFilter implements ExceptionFilter {
  private readonly logger = new Logger(AllExceptionsFilter.name);

  catch(exception: unknown, host: ArgumentsHost): void {
    const http = host.switchToHttp();
    const request = http.getRequest<Request>();
    const response = http.getResponse<Response>();

    const { statusCode, message } = this.describe(exception);
    if (statusCode >= 500) {
      this.logger.error(
        `${request.method} ${request.url} failed`,
        exception instanceof Error ? exception.stack : String(exception),
      );
    }

    const body: ErrorResponseDto = {
      statusCode,
      error: this.reasonPhrase(statusCode),
      message,
      path: request.url,
      timestamp: new Date().toISOString(),
    };
    response.status(statusCode).json(body);
  }

  private describe(exception: unknown): {
    statusCode: number;
    message: string | string[];
  } {
    if (exception instanceof HttpException) {
      const payload = exception.getResponse();
      const message =
        typeof payload === 'object' && payload !== null && 'message' in payload
          ? (payload as { message: string | string[] }).message
          : exception.message;
      return { statusCode: exception.getStatus(), message };
    }

    if (
      exception instanceof Prisma.PrismaClientKnownRequestError &&
      exception.code in PRISMA_ERRORS
    ) {
      const { status, cause } = PRISMA_ERRORS[exception.code];
      return {
        statusCode: status,
        message: `Database error ${exception.code}: ${cause}`,
      };
    }

    return {
      statusCode: HttpStatus.INTERNAL_SERVER_ERROR,
      message: 'Internal server error',
    };
  }

  private reasonPhrase(statusCode: number): string {
    const name = HttpStatus[statusCode] as string | undefined;
    if (!name) {
      return 'Error';
    }
    return name
      .toLowerCase()
      .split('_')
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(' ');
  }
}
