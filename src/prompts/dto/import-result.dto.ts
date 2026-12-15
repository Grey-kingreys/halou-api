import { ApiProperty } from '@nestjs/swagger';

export class ImportResultDto {
  @ApiProperty({ example: 120, description: 'Missions created by the import' })
  created: number;
}
