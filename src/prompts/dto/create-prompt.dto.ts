import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import {
  IsEnum,
  IsInt,
  IsNotEmpty,
  IsOptional,
  IsString,
  IsUUID,
  Max,
  MaxLength,
  Min,
  ValidateIf,
} from 'class-validator';
import { PromptStatus, PromptType, Theme } from '../../generated/prisma/enums';

export class CreatePromptDto {
  @ApiProperty({ enum: PromptType, enumName: 'PromptType' })
  @IsEnum(PromptType)
  type: PromptType;

  @ApiProperty({ enum: Theme, enumName: 'Theme' })
  @IsEnum(Theme)
  theme: Theme;

  @ApiPropertyOptional({
    example: 'Où se trouve le centre de santé le plus proche ?',
    maxLength: 500,
    description: 'French sentence to say. Required when type is TEXT.',
  })
  @ValidateIf((dto: CreatePromptDto) => dto.type === PromptType.TEXT)
  @IsString()
  @IsNotEmpty()
  @MaxLength(500)
  text?: string;

  @ApiPropertyOptional({
    example: 'prompts/images/market-01.jpg',
    description: 'Storage key of the image. Required when type is IMAGE.',
  })
  @ValidateIf((dto: CreatePromptDto) => dto.type === PromptType.IMAGE)
  @IsString()
  @IsNotEmpty()
  imageKey?: string;

  @ApiPropertyOptional({
    default: 5,
    minimum: 1,
    maximum: 1000,
    description: 'Target number of voices for each language (API-01)',
  })
  @IsOptional()
  @IsInt()
  @Min(1)
  @Max(1000)
  quotaPerLanguage?: number;

  @ApiPropertyOptional({
    enum: PromptStatus,
    enumName: 'PromptStatus',
    default: PromptStatus.ACTIVE,
  })
  @IsOptional()
  @IsEnum(PromptStatus)
  status?: PromptStatus;

  @ApiPropertyOptional({ format: 'uuid' })
  @IsOptional()
  @IsUUID()
  campaignId?: string;
}
