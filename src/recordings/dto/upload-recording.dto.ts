import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { Type } from 'class-transformer';
import {
  IsDate,
  IsEnum,
  IsInt,
  IsNumber,
  IsOptional,
  IsUUID,
  Max,
  Min,
} from 'class-validator';
import { Language } from '../../generated/prisma/enums';

/** Text fields of the multipart body of PUT /recordings/:id. */
export class UploadRecordingDto {
  @ApiProperty({ format: 'uuid' })
  @IsUUID()
  promptId: string;

  @ApiProperty({ enum: Language, enumName: 'Language' })
  @IsEnum(Language)
  language: Language;

  @ApiProperty({ example: 4200, minimum: 1, maximum: 600000 })
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(600000)
  durationMs: number;

  @ApiPropertyOptional({
    example: -23.5,
    description: 'Average loudness measured on the phone, in dBFS',
  })
  @IsOptional()
  @Type(() => Number)
  @IsNumber()
  loudnessDb?: number;

  @ApiProperty({
    type: String,
    format: 'date-time',
    description: 'When the contributor recorded it on the phone',
  })
  @Type(() => Date)
  @IsDate()
  recordedAt: Date;
}
