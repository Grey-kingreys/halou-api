import { ApiProperty } from '@nestjs/swagger';
import { AdminRole } from '../../generated/prisma/enums';

/** Web account as exposed by the API (never the password hash). */
export class AdminUserDto {
  @ApiProperty({ format: 'uuid' })
  id: string;

  @ApiProperty({ example: 'admin@kumakaan.local' })
  email: string;

  @ApiProperty({ enum: AdminRole, enumName: 'AdminRole' })
  role: AdminRole;

  @ApiProperty({ type: String, nullable: true, example: 'Aissatou Bah' })
  displayName: string | null;
}
