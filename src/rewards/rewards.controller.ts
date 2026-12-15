import { Controller, Get } from '@nestjs/common';
import {
  ApiBearerAuth,
  ApiForbiddenResponse,
  ApiOkResponse,
  ApiOperation,
  ApiTags,
  ApiUnauthorizedResponse,
} from '@nestjs/swagger';
import { CurrentUser } from '../common/decorators/current-user.decorator';
import { Roles } from '../common/decorators/roles.decorator';
import type { AuthUser } from '../common/types/auth-user.interface';
import { ErrorResponseDto } from '../common/types/error-response.dto';
import { Role } from '../common/types/role.enum';
import { RewardsSummaryDto } from './dto/rewards-summary.dto';
import { RewardsService } from './rewards.service';

@ApiTags('rewards')
@Controller('rewards')
export class RewardsController {
  constructor(private readonly rewards: RewardsService) {}

  @Get('me')
  @Roles(Role.CONTRIBUTOR)
  @ApiBearerAuth()
  @ApiOperation({ summary: 'Points balance and history (MOB-13, MOB-15)' })
  @ApiOkResponse({ type: RewardsSummaryDto })
  @ApiUnauthorizedResponse({ type: ErrorResponseDto })
  @ApiForbiddenResponse({ type: ErrorResponseDto })
  summary(@CurrentUser() user: AuthUser): Promise<RewardsSummaryDto> {
    return this.rewards.summary(user.sub);
  }
}
