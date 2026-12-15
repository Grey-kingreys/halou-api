import { ApiProperty } from '@nestjs/swagger';
import { Language, RecordingStatus } from '../../generated/prisma/enums';

export class RecordingDto {
  @ApiProperty({ format: 'uuid', description: 'UUID generated on the phone' })
  id: string;

  @ApiProperty({ format: 'uuid' })
  promptId: string;

  @ApiProperty({ enum: Language, enumName: 'Language' })
  language: Language;

  @ApiProperty({ example: 'audio/ogg' })
  mimeType: string;

  @ApiProperty({ example: 48213 })
  sizeBytes: number;

  @ApiProperty({ example: 4200 })
  durationMs: number;

  @ApiProperty({ type: Number, nullable: true, example: -23.5 })
  loudnessDb: number | null;

  @ApiProperty({ enum: RecordingStatus, enumName: 'RecordingStatus' })
  status: RecordingStatus;

  @ApiProperty({ type: String, format: 'date-time' })
  recordedAt: Date;

  @ApiProperty({ type: String, format: 'date-time' })
  createdAt: Date;
}
