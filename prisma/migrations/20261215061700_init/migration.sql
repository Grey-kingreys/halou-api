-- CreateEnum
CREATE TYPE "Language" AS ENUM ('PULAR', 'SOUSSOU', 'MALINKE');

-- CreateEnum
CREATE TYPE "Gender" AS ENUM ('FEMALE', 'MALE');

-- CreateEnum
CREATE TYPE "AgeRange" AS ENUM ('AGE_18_24', 'AGE_25_34', 'AGE_35_49', 'AGE_50_PLUS');

-- CreateEnum
CREATE TYPE "PromptType" AS ENUM ('TEXT', 'IMAGE');

-- CreateEnum
CREATE TYPE "Theme" AS ENUM ('HEALTH', 'MARKET', 'TRANSPORT', 'AGRICULTURE');

-- CreateEnum
CREATE TYPE "PromptStatus" AS ENUM ('DRAFT', 'ACTIVE', 'COMPLETED', 'ARCHIVED');

-- CreateEnum
CREATE TYPE "AssignmentStatus" AS ENUM ('RESERVED', 'RETURNED', 'EXPIRED');

-- CreateEnum
CREATE TYPE "RecordingStatus" AS ENUM ('RECEIVED', 'VALIDATED', 'REJECTED');

-- CreateEnum
CREATE TYPE "RejectionReason" AS ENUM ('NOISE', 'WRONG_SENTENCE', 'CUT');

-- CreateEnum
CREATE TYPE "RewardStatus" AS ENUM ('PENDING', 'CONFIRMED');

-- CreateEnum
CREATE TYPE "RewardEventType" AS ENUM ('RECORDING_VALIDATED', 'VALIDATION_DONE', 'STREAK_BONUS');

-- CreateEnum
CREATE TYPE "RedemptionStatus" AS ENUM ('REQUESTED', 'FULFILLED', 'CANCELLED');

-- CreateEnum
CREATE TYPE "AdminRole" AS ENUM ('ADMIN', 'COLLABORATOR');

-- CreateEnum
CREATE TYPE "CampaignStatus" AS ENUM ('DRAFT', 'ACTIVE', 'CLOSED');

-- CreateEnum
CREATE TYPE "ModerationTargetType" AS ENUM ('RECORDING', 'CONTRIBUTOR');

-- CreateEnum
CREATE TYPE "ModerationFlagStatus" AS ENUM ('OPEN', 'RESOLVED');

-- CreateTable
CREATE TABLE "contributor" (
    "id" UUID NOT NULL,
    "language" "Language" NOT NULL,
    "region" TEXT NOT NULL,
    "ageRange" "AgeRange" NOT NULL,
    "gender" "Gender" NOT NULL,
    "consentVersion" TEXT NOT NULL,
    "consentedAt" TIMESTAMP(3) NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "contributor_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "prompt" (
    "id" UUID NOT NULL,
    "type" "PromptType" NOT NULL,
    "theme" "Theme" NOT NULL,
    "text" TEXT,
    "imageKey" TEXT,
    "quotaPerLanguage" INTEGER NOT NULL DEFAULT 5,
    "status" "PromptStatus" NOT NULL DEFAULT 'ACTIVE',
    "campaignId" UUID,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "prompt_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "prompt_language_progress" (
    "promptId" UUID NOT NULL,
    "language" "Language" NOT NULL,
    "count" INTEGER NOT NULL DEFAULT 0,

    CONSTRAINT "prompt_language_progress_pkey" PRIMARY KEY ("promptId","language")
);

-- CreateTable
CREATE TABLE "assignment" (
    "id" UUID NOT NULL,
    "contributorId" UUID NOT NULL,
    "promptId" UUID NOT NULL,
    "language" "Language" NOT NULL,
    "status" "AssignmentStatus" NOT NULL DEFAULT 'RESERVED',
    "reservedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "expiresAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "assignment_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "recording" (
    "id" UUID NOT NULL,
    "contributorId" UUID NOT NULL,
    "promptId" UUID NOT NULL,
    "language" "Language" NOT NULL,
    "storageKey" TEXT NOT NULL,
    "mimeType" TEXT NOT NULL,
    "sizeBytes" INTEGER NOT NULL,
    "durationMs" INTEGER NOT NULL,
    "loudnessDb" DOUBLE PRECISION,
    "status" "RecordingStatus" NOT NULL DEFAULT 'RECEIVED',
    "recordedAt" TIMESTAMP(3) NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "recording_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "validation" (
    "id" UUID NOT NULL,
    "recordingId" UUID NOT NULL,
    "validatorId" UUID NOT NULL,
    "isApproved" BOOLEAN NOT NULL,
    "rejectionReason" "RejectionReason",
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "validation_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "reward_event" (
    "id" UUID NOT NULL,
    "contributorId" UUID NOT NULL,
    "type" "RewardEventType" NOT NULL,
    "points" INTEGER NOT NULL,
    "status" "RewardStatus" NOT NULL DEFAULT 'PENDING',
    "recordingId" UUID,
    "validationId" UUID,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "confirmedAt" TIMESTAMP(3),

    CONSTRAINT "reward_event_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "redemption" (
    "id" UUID NOT NULL,
    "contributorId" UUID NOT NULL,
    "offer" TEXT NOT NULL,
    "points" INTEGER NOT NULL,
    "phoneNumber" TEXT NOT NULL,
    "status" "RedemptionStatus" NOT NULL DEFAULT 'REQUESTED',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "redemption_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "admin_user" (
    "id" UUID NOT NULL,
    "email" TEXT NOT NULL,
    "passwordHash" TEXT NOT NULL,
    "role" "AdminRole" NOT NULL,
    "displayName" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "admin_user_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "campaign" (
    "id" UUID NOT NULL,
    "collaboratorId" UUID NOT NULL,
    "title" TEXT NOT NULL,
    "language" "Language" NOT NULL,
    "theme" "Theme",
    "targetHours" DOUBLE PRECISION NOT NULL,
    "budget" INTEGER,
    "status" "CampaignStatus" NOT NULL DEFAULT 'DRAFT',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "campaign_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "moderation_flag" (
    "id" UUID NOT NULL,
    "targetType" "ModerationTargetType" NOT NULL,
    "recordingId" UUID,
    "contributorId" UUID,
    "reason" TEXT NOT NULL,
    "status" "ModerationFlagStatus" NOT NULL DEFAULT 'OPEN',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "resolvedAt" TIMESTAMP(3),

    CONSTRAINT "moderation_flag_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "contributor_language_idx" ON "contributor"("language");

-- CreateIndex
CREATE INDEX "contributor_region_idx" ON "contributor"("region");

-- CreateIndex
CREATE INDEX "contributor_gender_idx" ON "contributor"("gender");

-- CreateIndex
CREATE INDEX "contributor_ageRange_idx" ON "contributor"("ageRange");

-- CreateIndex
CREATE INDEX "prompt_status_idx" ON "prompt"("status");

-- CreateIndex
CREATE INDEX "prompt_theme_idx" ON "prompt"("theme");

-- CreateIndex
CREATE INDEX "prompt_language_progress_language_count_idx" ON "prompt_language_progress"("language", "count");

-- CreateIndex
CREATE INDEX "assignment_status_expiresAt_idx" ON "assignment"("status", "expiresAt");

-- CreateIndex
CREATE UNIQUE INDEX "assignment_contributorId_promptId_key" ON "assignment"("contributorId", "promptId");

-- CreateIndex
CREATE INDEX "recording_contributorId_idx" ON "recording"("contributorId");

-- CreateIndex
CREATE INDEX "recording_promptId_idx" ON "recording"("promptId");

-- CreateIndex
CREATE INDEX "recording_language_status_idx" ON "recording"("language", "status");

-- CreateIndex
CREATE INDEX "recording_status_idx" ON "recording"("status");

-- CreateIndex
CREATE INDEX "validation_validatorId_idx" ON "validation"("validatorId");

-- CreateIndex
CREATE UNIQUE INDEX "validation_recordingId_validatorId_key" ON "validation"("recordingId", "validatorId");

-- CreateIndex
CREATE INDEX "reward_event_contributorId_status_idx" ON "reward_event"("contributorId", "status");

-- CreateIndex
CREATE INDEX "redemption_contributorId_idx" ON "redemption"("contributorId");

-- CreateIndex
CREATE UNIQUE INDEX "admin_user_email_key" ON "admin_user"("email");

-- CreateIndex
CREATE INDEX "moderation_flag_status_idx" ON "moderation_flag"("status");

-- AddForeignKey
ALTER TABLE "prompt" ADD CONSTRAINT "prompt_campaignId_fkey" FOREIGN KEY ("campaignId") REFERENCES "campaign"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "prompt_language_progress" ADD CONSTRAINT "prompt_language_progress_promptId_fkey" FOREIGN KEY ("promptId") REFERENCES "prompt"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "assignment" ADD CONSTRAINT "assignment_contributorId_fkey" FOREIGN KEY ("contributorId") REFERENCES "contributor"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "assignment" ADD CONSTRAINT "assignment_promptId_fkey" FOREIGN KEY ("promptId") REFERENCES "prompt"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "recording" ADD CONSTRAINT "recording_contributorId_fkey" FOREIGN KEY ("contributorId") REFERENCES "contributor"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "recording" ADD CONSTRAINT "recording_promptId_fkey" FOREIGN KEY ("promptId") REFERENCES "prompt"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "validation" ADD CONSTRAINT "validation_recordingId_fkey" FOREIGN KEY ("recordingId") REFERENCES "recording"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "validation" ADD CONSTRAINT "validation_validatorId_fkey" FOREIGN KEY ("validatorId") REFERENCES "contributor"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "reward_event" ADD CONSTRAINT "reward_event_contributorId_fkey" FOREIGN KEY ("contributorId") REFERENCES "contributor"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "reward_event" ADD CONSTRAINT "reward_event_recordingId_fkey" FOREIGN KEY ("recordingId") REFERENCES "recording"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "reward_event" ADD CONSTRAINT "reward_event_validationId_fkey" FOREIGN KEY ("validationId") REFERENCES "validation"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "redemption" ADD CONSTRAINT "redemption_contributorId_fkey" FOREIGN KEY ("contributorId") REFERENCES "contributor"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "campaign" ADD CONSTRAINT "campaign_collaboratorId_fkey" FOREIGN KEY ("collaboratorId") REFERENCES "admin_user"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "moderation_flag" ADD CONSTRAINT "moderation_flag_recordingId_fkey" FOREIGN KEY ("recordingId") REFERENCES "recording"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "moderation_flag" ADD CONSTRAINT "moderation_flag_contributorId_fkey" FOREIGN KEY ("contributorId") REFERENCES "contributor"("id") ON DELETE CASCADE ON UPDATE CASCADE;
