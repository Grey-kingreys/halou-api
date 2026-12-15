import {
  Body,
  Controller,
  Delete,
  Get,
  HttpCode,
  HttpStatus,
  Param,
  ParseUUIDPipe,
  Patch,
  Post,
  Query,
  UploadedFile,
  UploadedFiles,
  UseInterceptors,
} from '@nestjs/common';
import { FileInterceptor, FilesInterceptor } from '@nestjs/platform-express';
import {
  ApiBadRequestResponse,
  ApiBearerAuth,
  ApiBody,
  ApiConflictResponse,
  ApiConsumes,
  ApiCreatedResponse,
  ApiForbiddenResponse,
  ApiNoContentResponse,
  ApiNotFoundResponse,
  ApiNotImplementedResponse,
  ApiOkResponse,
  ApiOperation,
  ApiTags,
  ApiUnauthorizedResponse,
} from '@nestjs/swagger';
import { Roles } from '../common/decorators/roles.decorator';
import { ErrorResponseDto } from '../common/types/error-response.dto';
import { Role } from '../common/types/role.enum';
import { CreatePromptDto } from './dto/create-prompt.dto';
import { ImportResultDto } from './dto/import-result.dto';
import { ListPromptsQueryDto } from './dto/list-prompts-query.dto';
import { PromptDto } from './dto/prompt.dto';
import { UpdatePromptDto } from './dto/update-prompt.dto';
import { PromptsService } from './prompts.service';

@ApiTags('prompts')
@ApiBearerAuth()
@ApiUnauthorizedResponse({ type: ErrorResponseDto })
@ApiForbiddenResponse({ type: ErrorResponseDto })
@Roles(Role.ADMIN)
@Controller('prompts')
export class PromptsController {
  constructor(private readonly prompts: PromptsService) {}

  @Get()
  @ApiOperation({ summary: 'List missions with their quota progress' })
  @ApiOkResponse({ type: [PromptDto] })
  findAll(@Query() query: ListPromptsQueryDto): Promise<PromptDto[]> {
    return this.prompts.findAll(query);
  }

  @Get(':id')
  @ApiOperation({ summary: 'Get one mission' })
  @ApiOkResponse({ type: PromptDto })
  @ApiNotFoundResponse({ type: ErrorResponseDto })
  findOne(@Param('id', ParseUUIDPipe) id: string): Promise<PromptDto> {
    return this.prompts.findOne(id);
  }

  @Post()
  @ApiOperation({ summary: 'Create a mission and its quota counters' })
  @ApiCreatedResponse({ type: PromptDto })
  @ApiBadRequestResponse({ type: ErrorResponseDto })
  create(@Body() dto: CreatePromptDto): Promise<PromptDto> {
    return this.prompts.create(dto);
  }

  @Patch(':id')
  @ApiOperation({ summary: 'Update a mission, its quota or its status' })
  @ApiOkResponse({ type: PromptDto })
  @ApiBadRequestResponse({ type: ErrorResponseDto })
  @ApiNotFoundResponse({ type: ErrorResponseDto })
  update(
    @Param('id', ParseUUIDPipe) id: string,
    @Body() dto: UpdatePromptDto,
  ): Promise<PromptDto> {
    return this.prompts.update(id, dto);
  }

  @Delete(':id')
  @HttpCode(HttpStatus.NO_CONTENT)
  @ApiOperation({
    summary: 'Delete a mission',
    description: 'Refused (409) once recordings exist: archive it instead.',
  })
  @ApiNoContentResponse()
  @ApiNotFoundResponse({ type: ErrorResponseDto })
  @ApiConflictResponse({ type: ErrorResponseDto })
  remove(@Param('id', ParseUUIDPipe) id: string): Promise<void> {
    return this.prompts.remove(id);
  }

  @Post('import/sentences')
  @UseInterceptors(FileInterceptor('file'))
  @ApiOperation({ summary: 'Import TEXT missions from a CSV file' })
  @ApiConsumes('multipart/form-data')
  @ApiBody({
    schema: {
      type: 'object',
      required: ['file'],
      properties: {
        file: {
          type: 'string',
          format: 'binary',
          description: 'CSV with the columns theme,text',
        },
      },
    },
  })
  @ApiCreatedResponse({ type: ImportResultDto })
  @ApiNotImplementedResponse({ type: ErrorResponseDto })
  importSentences(
    @UploadedFile() file: Express.Multer.File,
  ): Promise<ImportResultDto> {
    return this.prompts.importSentences(file);
  }

  @Post('import/images')
  @UseInterceptors(FilesInterceptor('files'))
  @ApiOperation({ summary: 'Import IMAGE missions from image files' })
  @ApiConsumes('multipart/form-data')
  @ApiBody({
    schema: {
      type: 'object',
      required: ['files'],
      properties: {
        files: {
          type: 'array',
          items: { type: 'string', format: 'binary' },
        },
      },
    },
  })
  @ApiCreatedResponse({ type: ImportResultDto })
  @ApiNotImplementedResponse({ type: ErrorResponseDto })
  importImages(
    @UploadedFiles() files: Express.Multer.File[],
  ): Promise<ImportResultDto> {
    return this.prompts.importImages(files);
  }
}
