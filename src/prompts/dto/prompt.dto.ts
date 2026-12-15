import { ApiProperty } from '@nestjs/swagger';
import {
  Language,
  PromptStatus,
  PromptType,
  Theme,
} from '../../generated/prisma/enums';

/** Quota counter of a mission for one language (API-01). */
export class PromptLanguageProgressDto {
  @ApiProperty({ enum: Language, enumName: 'Language' })
  language: Language;

  @ApiProperty({ example: 2 })
  count: number;
}

export class PromptDto {
  @ApiProperty({ format: 'uuid' })
  id: string;

  @ApiProperty({ enum: PromptType, enumName: 'PromptType' })
  type: PromptType;

  @ApiProperty({ enum: Theme, enumName: 'Theme' })
  theme: Theme;

  @ApiProperty({ type: String, nullable: true })
  text: string | null;

  @ApiProperty({ type: String, nullable: true })
  imageKey: string | null;

  @ApiProperty({ example: 5 })
  quotaPerLanguage: number;

  @ApiProperty({ enum: PromptStatus, enumName: 'PromptStatus' })
  status: PromptStatus;

  @ApiProperty({ type: String, format: 'uuid', nullable: true })
  campaignId: string | null;

  @ApiProperty({ type: [PromptLanguageProgressDto] })
  progress: PromptLanguageProgressDto[];

  @ApiProperty({ type: String, format: 'date-time' })
  createdAt: Date;

  @ApiProperty({ type: String, format: 'date-time' })
  updatedAt: Date;
}
