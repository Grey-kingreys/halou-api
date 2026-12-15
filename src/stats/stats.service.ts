import { Injectable, NotImplementedException } from '@nestjs/common';
import { StatsDto } from './dto/stats.dto';

@Injectable()
export class StatsService {
  // TODO(API-12): sum collected and validated recording durations, in hours, by language, region, gender and age range.
  compute(): Promise<StatsDto> {
    throw new NotImplementedException('Not implemented yet: API-12');
  }
}
