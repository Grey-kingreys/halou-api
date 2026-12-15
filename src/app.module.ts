import { Module } from '@nestjs/common';
import { APP_GUARD } from '@nestjs/core';
import { AssignmentsModule } from './assignments/assignments.module';
import { AuthModule } from './auth/auth.module';
import { JwtAuthGuard } from './common/guards/jwt-auth.guard';
import { RolesGuard } from './common/guards/roles.guard';
import { AppConfigModule } from './config/app-config.module';
import { ContributorsModule } from './contributors/contributors.module';
import { ExportModule } from './export/export.module';
import { HealthModule } from './health/health.module';
import { PrismaModule } from './prisma/prisma.module';
import { PromptsModule } from './prompts/prompts.module';
import { RecordingsModule } from './recordings/recordings.module';
import { RewardsModule } from './rewards/rewards.module';
import { StatsModule } from './stats/stats.module';
import { StorageModule } from './storage/storage.module';
import { ValidationsModule } from './validations/validations.module';

@Module({
  imports: [
    AppConfigModule,
    PrismaModule,
    StorageModule,
    HealthModule,
    AuthModule,
    ContributorsModule,
    PromptsModule,
    AssignmentsModule,
    RecordingsModule,
    ValidationsModule,
    RewardsModule,
    StatsModule,
    ExportModule,
  ],
  providers: [
    // Order matters: authentication first, then role checks.
    { provide: APP_GUARD, useClass: JwtAuthGuard },
    { provide: APP_GUARD, useClass: RolesGuard },
  ],
})
export class AppModule {}
