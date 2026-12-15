import { OmitType, PartialType } from '@nestjs/swagger';
import { RegisterContributorDto } from './register-contributor.dto';

export class UpdateContributorDto extends PartialType(
  OmitType(RegisterContributorDto, ['id'] as const),
) {}
