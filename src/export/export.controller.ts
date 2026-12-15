import { Controller, Get, Query, StreamableFile } from '@nestjs/common';
import {
  ApiBearerAuth,
  ApiForbiddenResponse,
  ApiNotImplementedResponse,
  ApiOkResponse,
  ApiOperation,
  ApiProduces,
  ApiTags,
  ApiUnauthorizedResponse,
} from '@nestjs/swagger';
import { Roles } from '../common/decorators/roles.decorator';
import { ErrorResponseDto } from '../common/types/error-response.dto';
import { Role } from '../common/types/role.enum';
import { ExportQueryDto } from './dto/export-query.dto';
import { ExportService } from './export.service';

@ApiTags('export')
@Controller('export')
export class ExportController {
  constructor(private readonly exporter: ExportService) {}

  @Get('huggingface')
  @Roles(Role.ADMIN)
  @ApiBearerAuth()
  @ApiOperation({
    summary: 'Hugging Face dataset: validated audios and metadata.csv (zip)',
  })
  @ApiProduces('application/zip')
  @ApiOkResponse({ schema: { type: 'string', format: 'binary' } })
  @ApiUnauthorizedResponse({ type: ErrorResponseDto })
  @ApiForbiddenResponse({ type: ErrorResponseDto })
  @ApiNotImplementedResponse({ type: ErrorResponseDto })
  huggingFace(@Query() query: ExportQueryDto): Promise<StreamableFile> {
    return this.exporter.huggingFace(query);
  }
}
