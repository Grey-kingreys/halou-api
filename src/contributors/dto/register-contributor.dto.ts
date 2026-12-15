import { ApiProperty } from '@nestjs/swagger';
import { Type } from 'class-transformer';
import {
  IsDate,
  IsEnum,
  IsNotEmpty,
  IsString,
  IsUUID,
  MaxLength,
} from 'class-validator';
import { AgeRange, Gender, Language } from '../../generated/prisma/enums';

export class RegisterContributorDto {
  @ApiProperty({
    format: 'uuid',
    description: 'Contributor id generated on the phone (MOB-03)',
  })
  @IsUUID()
  id: string;

  @ApiProperty({ enum: Language, enumName: 'Language' })
  @IsEnum(Language)
  language: Language;

  @ApiProperty({ example: 'Conakry', maxLength: 100 })
  @IsString()
  @IsNotEmpty()
  @MaxLength(100)
  region: string;

  @ApiProperty({ enum: AgeRange, enumName: 'AgeRange' })
  @IsEnum(AgeRange)
  ageRange: AgeRange;

  @ApiProperty({ enum: Gender, enumName: 'Gender' })
  @IsEnum(Gender)
  gender: Gender;

  @ApiProperty({ example: '2026-12-01', maxLength: 50 })
  @IsString()
  @IsNotEmpty()
  @MaxLength(50)
  consentVersion: string;

  @ApiProperty({
    type: String,
    format: 'date-time',
    description: 'When the contributor accepted the consent (MOB-02)',
  })
  @Type(() => Date)
  @IsDate()
  consentedAt: Date;
}
