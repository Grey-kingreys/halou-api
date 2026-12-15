import { ApiProperty } from '@nestjs/swagger';
import { AdminUserDto } from './admin-user.dto';

export class LoginResponseDto {
  @ApiProperty({ description: 'JWT to send as "Authorization: Bearer <jwt>"' })
  accessToken: string;

  @ApiProperty({ enum: ['Bearer'], example: 'Bearer' })
  tokenType: 'Bearer';

  @ApiProperty({
    example: '8h',
    description: 'Token lifetime (JWT_EXPIRES_IN)',
  })
  expiresIn: string;

  @ApiProperty({ type: AdminUserDto })
  user: AdminUserDto;
}
