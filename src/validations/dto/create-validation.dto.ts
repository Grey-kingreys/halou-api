import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { IsBoolean, IsEnum, IsUUID, ValidateIf } from 'class-validator';
import { RejectionReason } from '../../generated/prisma/enums';

export class CreateValidationDto {
  @ApiProperty({
    format: 'uuid',
    description: 'Vote id generated on the phone, makes the call idempotent',
  })
  @IsUUID()
  id: string;

  @ApiProperty({ format: 'uuid' })
  @IsUUID()
  recordingId: string;

  @ApiProperty({ description: 'true when the recording is good' })
  @IsBoolean()
  isApproved: boolean;

  @ApiPropertyOptional({
    enum: RejectionReason,
    enumName: 'RejectionReason',
    description: 'Required when isApproved is false (MOB-12)',
  })
  @ValidateIf((dto: CreateValidationDto) => dto.isApproved === false)
  @IsEnum(RejectionReason)
  rejectionReason?: RejectionReason;
}
