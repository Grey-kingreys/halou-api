import { ApiProperty } from '@nestjs/swagger';
import { RejectionReason } from '../../generated/prisma/enums';

export class ValidationDto {
  @ApiProperty({ format: 'uuid' })
  id: string;

  @ApiProperty({ format: 'uuid' })
  recordingId: string;

  @ApiProperty()
  isApproved: boolean;

  @ApiProperty({
    enum: RejectionReason,
    enumName: 'RejectionReason',
    nullable: true,
  })
  rejectionReason: RejectionReason | null;

  @ApiProperty({ type: String, format: 'date-time' })
  createdAt: Date;
}
