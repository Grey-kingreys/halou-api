// Development seed, run with `pnpm db:seed` (prisma db seed).
// Idempotent: safe to run several times.
import 'dotenv/config';
import { PrismaPg } from '@prisma/adapter-pg';
import { hash } from 'bcryptjs';
import { PrismaClient } from '../src/generated/prisma/client';
import {
  AdminRole,
  Language,
  PromptType,
  Theme,
} from '../src/generated/prisma/enums';

const SAMPLE_SENTENCES: Record<Theme, string[]> = {
  HEALTH: [
    'Où se trouve le centre de santé le plus proche ?',
    "J'ai de la fièvre depuis deux jours.",
    "L'enfant doit prendre ce médicament trois fois par jour.",
  ],
  MARKET: [
    "Combien coûte un kilo de riz aujourd'hui ?",
    "Je voudrais trois tas de tomates, s'il vous plaît.",
    'Le marché ouvre tôt le samedi.',
  ],
  TRANSPORT: [
    'À quelle heure part le taxi pour Kindia ?',
    "Arrêtez-vous au prochain carrefour, s'il vous plaît.",
    'La route est coupée après le pont.',
  ],
  AGRICULTURE: [
    'Les pluies arrivent, il faut préparer les champs.',
    "Cette année, la récolte d'arachide est bonne.",
    'Où peut-on acheter des semences de maïs ?',
  ],
};

function requireEnv(name: string): string {
  const value = process.env[name];
  if (!value) {
    throw new Error(`Missing environment variable ${name} (see .env.example)`);
  }
  return value;
}

async function main(): Promise<void> {
  const prisma = new PrismaClient({
    adapter: new PrismaPg({ connectionString: requireEnv('DATABASE_URL') }),
  });

  try {
    const email = requireEnv('ADMIN_EMAIL').toLowerCase();
    const passwordHash = await hash(requireEnv('ADMIN_PASSWORD'), 10);
    await prisma.adminUser.upsert({
      where: { email },
      update: { passwordHash, role: AdminRole.ADMIN },
      create: { email, passwordHash, role: AdminRole.ADMIN },
    });
    console.log(`ADMIN account ready: ${email}`);

    let created = 0;
    for (const [theme, sentences] of Object.entries(SAMPLE_SENTENCES)) {
      for (const text of sentences) {
        const exists = await prisma.prompt.findFirst({ where: { text } });
        if (exists) {
          continue;
        }
        await prisma.prompt.create({
          data: {
            type: PromptType.TEXT,
            theme: theme as Theme,
            text,
            progress: {
              createMany: {
                data: Object.values(Language).map((language) => ({ language })),
              },
            },
          },
        });
        created += 1;
      }
    }
    console.log(`Missions created: ${created}`);
  } finally {
    await prisma.$disconnect();
  }
}

main().catch((error: unknown) => {
  console.error(error);
  process.exit(1);
});
