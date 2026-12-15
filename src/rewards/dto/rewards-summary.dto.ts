import { ApiProperty } from '@nestjs/swagger';
import { RewardEventType, RewardStatus } from '../../generated/prisma/enums';

export class RewardEventDto {
  @ApiProperty({ format: 'uuid' })
  id: string;

  @ApiProperty({ enum: RewardEventType, enumName: 'RewardEventType' })
  type: RewardEventType;

  @ApiProperty({ example: 10 })
  points: number;

  @ApiProperty({ enum: RewardStatus, enumName: 'RewardStatus' })
  status: RewardStatus;

  @ApiProperty({ type: String, format: 'uuid', nullable: true })
  recordingId: string | null;

  @ApiProperty({ type: String, format: 'uuid', nullable: true })
  validationId: string | null;

  @ApiProperty({ type: String, format: 'date-time' })
  createdAt: Date;

  @ApiProperty({ type: String, format: 'date-time', nullable: true })
  confirmedAt: Date | null;
}

export class RewardsSummaryDto {
  @ApiProperty({ example: 120, description: 'Points confirmed by the server' })
  confirmedPoints: number;

  @ApiProperty({ example: 20, description: 'Points waiting for confirmation' })
  pendingPoints: number;

  @ApiProperty({ type: [RewardEventDto] })
  events: RewardEventDto[];
}
