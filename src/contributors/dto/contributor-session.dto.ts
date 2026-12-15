import { ApiProperty } from '@nestjs/swagger';
import { ContributorDto } from './contributor.dto';

export class ContributorSessionDto {
  @ApiProperty({
    description:
      'Contributor JWT (role CONTRIBUTOR), to send as "Authorization: Bearer <jwt>"',
  })
  accessToken: string;

  @ApiProperty({ enum: ['Bearer'], example: 'Bearer' })
  tokenType: 'Bearer';

  @ApiProperty({
    example: '365d',
    description: 'Token lifetime (CONTRIBUTOR_JWT_EXPIRES_IN)',
  })
  expiresIn: string;

  @ApiProperty({ type: ContributorDto })
  contributor: ContributorDto;
}
