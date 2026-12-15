import { ApiProperty } from '@nestjs/swagger';
import { AgeRange, Gender, Language } from '../../generated/prisma/enums';

export class ContributorDto {
  @ApiProperty({ format: 'uuid' })
  id: string;

  @ApiProperty({ enum: Language, enumName: 'Language' })
  language: Language;

  @ApiProperty({ example: 'Conakry' })
  region: string;

  @ApiProperty({ enum: AgeRange, enumName: 'AgeRange' })
  ageRange: AgeRange;

  @ApiProperty({ enum: Gender, enumName: 'Gender' })
  gender: Gender;

  @ApiProperty({ example: '2026-12-01' })
  consentVersion: string;

  @ApiProperty({ type: String, format: 'date-time' })
  consentedAt: Date;

  @ApiProperty({ type: String, format: 'date-time' })
  createdAt: Date;

  @ApiProperty({ type: String, format: 'date-time' })
  updatedAt: Date;
}
