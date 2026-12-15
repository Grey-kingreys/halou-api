import {
  Injectable,
  NotFoundException,
  NotImplementedException,
} from '@nestjs/common';
import { Language } from '../generated/prisma/enums';
import { PrismaService } from '../prisma/prisma.service';
import { CreatePromptDto } from './dto/create-prompt.dto';
import { ImportResultDto } from './dto/import-result.dto';
import { ListPromptsQueryDto } from './dto/list-prompts-query.dto';
import { PromptDto } from './dto/prompt.dto';
import { UpdatePromptDto } from './dto/update-prompt.dto';

const WITH_PROGRESS = {
  progress: {
    select: { language: true, count: true },
    orderBy: { language: 'asc' },
  },
} as const;

@Injectable()
export class PromptsService {
  constructor(private readonly prisma: PrismaService) {}

  findAll(query: ListPromptsQueryDto): Promise<PromptDto[]> {
    return this.prisma.prompt.findMany({
      where: query,
      include: WITH_PROGRESS,
      orderBy: { createdAt: 'desc' },
    });
  }

  async findOne(id: string): Promise<PromptDto> {
    const prompt = await this.prisma.prompt.findUnique({
      where: { id },
      include: WITH_PROGRESS,
    });
    if (!prompt) {
      throw new NotFoundException(`Prompt ${id} does not exist`);
    }
    return prompt;
  }

  /** Creates the mission with one zeroed quota counter per language. */
  create(dto: CreatePromptDto): Promise<PromptDto> {
    return this.prisma.prompt.create({
      data: {
        ...dto,
        progress: {
          createMany: {
            data: Object.values(Language).map((language) => ({ language })),
          },
        },
      },
      include: WITH_PROGRESS,
    });
  }

  async update(id: string, dto: UpdatePromptDto): Promise<PromptDto> {
    await this.findOne(id);
    return this.prisma.prompt.update({
      where: { id },
      data: dto,
      include: WITH_PROGRESS,
    });
  }

  /** Fails with 409 (P2003) once the mission has recordings: archive it instead. */
  async remove(id: string): Promise<void> {
    await this.findOne(id);
    await this.prisma.prompt.delete({ where: { id } });
  }

  // TODO(API-05): parse a CSV of French sentences (theme, text) and create one
  // TEXT mission per line, skipping duplicates.
  importSentences(_file: Express.Multer.File): Promise<ImportResultDto> {
    throw new NotImplementedException('Not implemented yet: API-05');
  }

  // TODO(API-05): store each image through StorageService and create one
  // IMAGE mission per file for the given theme.
  importImages(_files: Express.Multer.File[]): Promise<ImportResultDto> {
    throw new NotImplementedException('Not implemented yet: API-05');
  }
}
