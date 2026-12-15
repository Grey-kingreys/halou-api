import { Injectable, NotImplementedException } from '@nestjs/common';
import { AssignmentBatchDto } from './dto/assignment-batch.dto';

@Injectable()
export class AssignmentsService {
  // TODO(API-01): skip missions whose quota is reached for the contributor's language.
  // TODO(API-02): never hand out a mission the contributor already received.
  // TODO(API-03): reserve a batch of 10 missions for 48 hours and release expired ones.
  // TODO(API-04): serve the least covered missions, languages, regions and genders first.
  reserveBatch(_contributorId: string): Promise<AssignmentBatchDto> {
    throw new NotImplementedException('Not implemented yet: API-01..04');
  }
}
