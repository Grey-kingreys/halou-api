import { ApiProperty } from '@nestjs/swagger';
import { Language, PromptType, Theme } from '../../generated/prisma/enums';

/** One mission reserved for the contributor, ready to use offline. */
export class AssignedMissionDto {
  @ApiProperty({ format: 'uuid' })
  assignmentId: string;

  @ApiProperty({ format: 'uuid' })
  promptId: string;

  @ApiProperty({ enum: PromptType, enumName: 'PromptType' })
  type: PromptType;

  @ApiProperty({ enum: Theme, enumName: 'Theme' })
  theme: Theme;

  @ApiProperty({ enum: Language, enumName: 'Language' })
  language: Language;

  @ApiProperty({ type: String, nullable: true })
  text: string | null;

  @ApiProperty({
    type: String,
    nullable: true,
    description: 'URL of the image to describe, for IMAGE missions',
  })
  imageUrl: string | null;
}

export class AssignmentBatchDto {
  @ApiProperty({
    type: String,
    format: 'date-time',
    description: 'End of the reservation (API-03)',
  })
  expiresAt: Date;

  @ApiProperty({ type: [AssignedMissionDto] })
  missions: AssignedMissionDto[];
}
