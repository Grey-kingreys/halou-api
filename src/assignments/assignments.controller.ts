import { Controller, Post } from '@nestjs/common';
import {
  ApiBearerAuth,
  ApiCreatedResponse,
  ApiForbiddenResponse,
  ApiNotImplementedResponse,
  ApiOperation,
  ApiTags,
  ApiUnauthorizedResponse,
} from '@nestjs/swagger';
import { CurrentUser } from '../common/decorators/current-user.decorator';
import { Roles } from '../common/decorators/roles.decorator';
import type { AuthUser } from '../common/types/auth-user.interface';
import { ErrorResponseDto } from '../common/types/error-response.dto';
import { Role } from '../common/types/role.enum';
import { AssignmentsService } from './assignments.service';
import { AssignmentBatchDto } from './dto/assignment-batch.dto';

@ApiTags('assignments')
@Controller('assignments')
export class AssignmentsController {
  constructor(private readonly assignments: AssignmentsService) {}

  @Post('batch')
  @Roles(Role.CONTRIBUTOR)
  @ApiBearerAuth()
  @ApiOperation({
    summary: 'Reserve a batch of missions to work offline (API-01 to API-04)',
  })
  @ApiCreatedResponse({ type: AssignmentBatchDto })
  @ApiUnauthorizedResponse({ type: ErrorResponseDto })
  @ApiForbiddenResponse({ type: ErrorResponseDto })
  @ApiNotImplementedResponse({ type: ErrorResponseDto })
  reserveBatch(@CurrentUser() user: AuthUser): Promise<AssignmentBatchDto> {
    return this.assignments.reserveBatch(user.sub);
  }
}
