import { ApiPropertyOptional } from '@nestjs/swagger';
import { IsEnum, IsOptional } from 'class-validator';
import { PromptStatus, PromptType, Theme } from '../../generated/prisma/enums';

export class ListPromptsQueryDto {
  @ApiPropertyOptional({ enum: PromptType, enumName: 'PromptType' })
  @IsOptional()
  @IsEnum(PromptType)
  type?: PromptType;

  @ApiPropertyOptional({ enum: Theme, enumName: 'Theme' })
  @IsOptional()
  @IsEnum(Theme)
  theme?: Theme;

  @ApiPropertyOptional({ enum: PromptStatus, enumName: 'PromptStatus' })
  @IsOptional()
  @IsEnum(PromptStatus)
  status?: PromptStatus;
}
