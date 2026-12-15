import { ApiProperty } from '@nestjs/swagger';

/** Body of every error response, produced by AllExceptionsFilter. */
export class ErrorResponseDto {
  @ApiProperty({ example: 400 })
  statusCode: number;

  @ApiProperty({ example: 'Bad Request' })
  error: string;

  @ApiProperty({
    oneOf: [{ type: 'string' }, { type: 'array', items: { type: 'string' } }],
    example: ['language must be one of the following values: PULAR'],
  })
  message: string | string[];

  @ApiProperty({ example: '/api/v1/contributors' })
  path: string;

  @ApiProperty({ example: '2026-12-15T10:00:00.000Z' })
  timestamp: string;
}
