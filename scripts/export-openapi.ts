// Writes openapi.json, the contract consumed by the web platform and the
// mobile app. Run with `pnpm openapi:export`.
//
// The app is created but never initialised: no lifecycle hook runs, so
// PrismaService never calls $connect() and no port is opened.
import './openapi-env';
import { NestFactory } from '@nestjs/core';
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { AppModule } from '../src/app.module';
import { configureApp, createOpenApiDocument } from '../src/app.setup';

async function exportOpenApi(): Promise<void> {
  const app = await NestFactory.create(AppModule, { logger: ['error'] });
  configureApp(app);
  const document = createOpenApiDocument(app);

  const target = resolve(__dirname, '..', 'openapi.json');
  writeFileSync(target, `${JSON.stringify(document, null, 2)}\n`);
  console.log(`OpenAPI document written to ${target}`);
}

exportOpenApi().catch((error: unknown) => {
  console.error(error);
  process.exit(1);
});
