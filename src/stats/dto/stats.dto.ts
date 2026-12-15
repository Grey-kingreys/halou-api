import { ApiProperty } from '@nestjs/swagger';

/** Collected and validated audio for one value of a dimension. */
export class StatsBucketDto {
  @ApiProperty({
    example: 'PULAR',
    description: 'Value of the dimension (language, region, gender, age range)',
  })
  key: string;

  @ApiProperty({ example: 12.5 })
  collectedHours: number;

  @ApiProperty({ example: 8.25 })
  validatedHours: number;
}

export class StatsDto {
  @ApiProperty({ example: 40.5 })
  totalCollectedHours: number;

  @ApiProperty({ example: 22 })
  totalValidatedHours: number;

  @ApiProperty({ type: [StatsBucketDto] })
  byLanguage: StatsBucketDto[];

  @ApiProperty({ type: [StatsBucketDto] })
  byRegion: StatsBucketDto[];

  @ApiProperty({ type: [StatsBucketDto] })
  byGender: StatsBucketDto[];

  @ApiProperty({ type: [StatsBucketDto] })
  byAgeRange: StatsBucketDto[];
}
