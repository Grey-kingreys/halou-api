import 'dotenv/config';
import { defineConfig } from 'prisma/config';

export default defineConfig({
  schema: 'prisma/schema.prisma',
  migrations: {
    path: 'prisma/migrations',
    seed: 'ts-node --transpile-only prisma/seed.ts',
  },
  datasource: {
    // Not read through env() so that `prisma generate` and `prisma validate`
    // work without a database URL (fresh clone, CI).
    url: process.env.DATABASE_URL ?? '',
  },
});
