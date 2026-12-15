import {
  Injectable,
  NotImplementedException,
  StreamableFile,
} from '@nestjs/common';
import { ExportQueryDto } from './dto/export-query.dto';

@Injectable()
export class ExportService {
  // TODO(API-12): stream a zip of the validated audios with a metadata.csv keyed by a pseudonymised contributor id.
  huggingFace(_query: ExportQueryDto): Promise<StreamableFile> {
    throw new NotImplementedException('Not implemented yet: API-12');
  }
}
