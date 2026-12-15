import {
  Body,
  Controller,
  Get,
  HttpCode,
  HttpStatus,
  Patch,
  Post,
} from '@nestjs/common';
import {
  ApiBadRequestResponse,
  ApiBearerAuth,
  ApiForbiddenResponse,
  ApiNotFoundResponse,
  ApiOkResponse,
  ApiOperation,
  ApiTags,
  ApiUnauthorizedResponse,
} from '@nestjs/swagger';
import { CurrentUser } from '../common/decorators/current-user.decorator';
import { Public } from '../common/decorators/public.decorator';
import { Roles } from '../common/decorators/roles.decorator';
import type { AuthUser } from '../common/types/auth-user.interface';
import { ErrorResponseDto } from '../common/types/error-response.dto';
import { Role } from '../common/types/role.enum';
import { Contributor } from '../generated/prisma/client';
import { ContributorsService } from './contributors.service';
import { ContributorDto } from './dto/contributor.dto';
import { ContributorSessionDto } from './dto/contributor-session.dto';
import { RegisterContributorDto } from './dto/register-contributor.dto';
import { UpdateContributorDto } from './dto/update-contributor.dto';

@ApiTags('contributors')
@Controller('contributors')
export class ContributorsController {
  constructor(private readonly contributors: ContributorsService) {}

  @Post()
  @Public()
  @HttpCode(HttpStatus.OK)
  @ApiOperation({
    summary: 'Register a contributor and get a contributor token',
    description:
      'Idempotent on the phone UUID: replaying the call returns the existing profile, unchanged, with a new token.',
  })
  @ApiOkResponse({ type: ContributorSessionDto })
  @ApiBadRequestResponse({ type: ErrorResponseDto })
  register(
    @Body() dto: RegisterContributorDto,
  ): Promise<ContributorSessionDto> {
    return this.contributors.register(dto);
  }

  @Get('me')
  @Roles(Role.CONTRIBUTOR)
  @ApiBearerAuth()
  @ApiOperation({ summary: 'Profile of the authenticated contributor' })
  @ApiOkResponse({ type: ContributorDto })
  @ApiUnauthorizedResponse({ type: ErrorResponseDto })
  @ApiForbiddenResponse({ type: ErrorResponseDto })
  @ApiNotFoundResponse({ type: ErrorResponseDto })
  findMe(@CurrentUser() user: AuthUser): Promise<Contributor> {
    return this.contributors.findMe(user.sub);
  }

  @Patch('me')
  @Roles(Role.CONTRIBUTOR)
  @ApiBearerAuth()
  @ApiOperation({ summary: 'Update the profile or the consent' })
  @ApiOkResponse({ type: ContributorDto })
  @ApiBadRequestResponse({ type: ErrorResponseDto })
  @ApiUnauthorizedResponse({ type: ErrorResponseDto })
  @ApiForbiddenResponse({ type: ErrorResponseDto })
  @ApiNotFoundResponse({ type: ErrorResponseDto })
  updateMe(
    @CurrentUser() user: AuthUser,
    @Body() dto: UpdateContributorDto,
  ): Promise<Contributor> {
    return this.contributors.updateMe(user.sub, dto);
  }
}
