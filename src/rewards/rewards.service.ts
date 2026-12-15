import { Injectable } from '@nestjs/common';
import { RewardStatus } from '../generated/prisma/enums';
import { PrismaService } from '../prisma/prisma.service';
import { RewardsSummaryDto } from './dto/rewards-summary.dto';

// TODO(API-09): credit 10 points per validated recording and 2 per vote, only
// once the recording is validated, plus the streak bonus (MOB-14).
@Injectable()
export class RewardsService {
  constructor(private readonly prisma: PrismaService) {}

  async summary(contributorId: string): Promise<RewardsSummaryDto> {
    const [totals, events] = await Promise.all([
      this.prisma.rewardEvent.groupBy({
        by: ['status'],
        where: { contributorId },
        _sum: { points: true },
      }),
      this.prisma.rewardEvent.findMany({
        where: { contributorId },
        orderBy: { createdAt: 'desc' },
        select: {
          id: true,
          type: true,
          points: true,
          status: true,
          recordingId: true,
          validationId: true,
          createdAt: true,
          confirmedAt: true,
        },
      }),
    ]);

    const sumFor = (status: RewardStatus): number =>
      totals.find((total) => total.status === status)?._sum.points ?? 0;

    return {
      confirmedPoints: sumFor(RewardStatus.CONFIRMED),
      pendingPoints: sumFor(RewardStatus.PENDING),
      events,
    };
  }
}
