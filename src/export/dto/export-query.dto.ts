import { ApiPropertyOptional } from '@nestjs/swagger';
import { IsEnum, IsOptional } from 'class-validator';
import { Language } from '../../generated/prisma/enums';

export class ExportQueryDto {
  @ApiPropertyOptional({
    enum: Language,
    enumName: 'Language',
    description: 'Only export this language (all languages when omitted)',
  })
  @IsOptional()
  @IsEnum(Language)
  language?: Language;
}
