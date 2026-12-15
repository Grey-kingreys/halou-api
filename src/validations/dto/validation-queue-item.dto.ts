import { ApiProperty } from '@nestjs/swagger';
import { Language, PromptType } from '../../generated/prisma/enums';

/** A recording from another contributor, waiting for votes. */
export class ValidationQueueItemDto {
  @ApiProperty({ format: 'uuid' })
  recordingId: string;

  @ApiProperty({ enum: Language, enumName: 'Language' })
  language: Language;

  @ApiProperty({ example: 4200 })
  durationMs: number;

  @ApiProperty({ description: 'URL of the audio file to listen to' })
  audioUrl: string;

  @ApiProperty({ enum: PromptType, enumName: 'PromptType' })
  promptType: PromptType;

  @ApiProperty({
    type: String,
    nullable: true,
    description: 'Sentence the contributor had to say (TEXT missions)',
  })
  promptText: string | null;

  @ApiProperty({
    type: String,
    nullable: true,
    description: 'Image the contributor had to describe (IMAGE missions)',
  })
  promptImageUrl: string | null;
}
