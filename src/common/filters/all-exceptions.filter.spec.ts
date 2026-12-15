import {
  ArgumentsHost,
  BadRequestException,
  Logger,
  NotImplementedException,
} from '@nestjs/common';
import { Prisma } from '../../generated/prisma/client';
import { AllExceptionsFilter } from './all-exceptions.filter';

function hostFor(url: string) {
  const json = jest.fn();
  const status = jest.fn().mockReturnValue({ json });
  const host = {
    switchToHttp: () => ({
      getRequest: () => ({ method: 'GET', url }),
      getResponse: () => ({ status }),
    }),
  } as unknown as ArgumentsHost;
  return { host, status, json };
}

describe('AllExceptionsFilter', () => {
  const filter = new AllExceptionsFilter();

  beforeAll(() => {
    jest.spyOn(Logger.prototype, 'error').mockImplementation(() => undefined);
  });

  it('formats an HttpException as { statusCode, error, message, path, timestamp }', () => {
    const { host, status, json } = hostFor('/api/v1/stats');

    filter.catch(
      new NotImplementedException('Not implemented yet: API-12'),
      host,
    );

    expect(status).toHaveBeenCalledWith(501);
    expect(json).toHaveBeenCalledWith({
      statusCode: 501,
      error: 'Not Implemented',
      message: 'Not implemented yet: API-12',
      path: '/api/v1/stats',
      timestamp: expect.any(String) as unknown,
    });
  });

  it('keeps the list of validation messages', () => {
    const { host, json } = hostFor('/api/v1/auth/login');

    filter.catch(
      new BadRequestException([
        'email must be an email',
        'property foo should not exist',
      ]),
      host,
    );

    expect(json).toHaveBeenCalledWith(
      expect.objectContaining({
        statusCode: 400,
        error: 'Bad Request',
        message: ['email must be an email', 'property foo should not exist'],
      }),
    );
  });

  it('maps a Prisma unique constraint error to 409', () => {
    const { host, status, json } = hostFor('/api/v1/validations');
    const error = new Prisma.PrismaClientKnownRequestError('Unique failed', {
      code: 'P2002',
      clientVersion: 'test',
    });

    filter.catch(error, host);

    expect(status).toHaveBeenCalledWith(409);
    expect(json).toHaveBeenCalledWith(
      expect.objectContaining({ statusCode: 409, error: 'Conflict' }),
    );
  });

  it('hides unknown errors behind a 500 without leaking details', () => {
    const { host, status, json } = hostFor('/api/v1/health');

    filter.catch(new Error('connection string with secrets'), host);

    expect(status).toHaveBeenCalledWith(500);
    expect(json).toHaveBeenCalledWith(
      expect.objectContaining({
        statusCode: 500,
        error: 'Internal Server Error',
        message: 'Internal server error',
      }),
    );
  });
});
