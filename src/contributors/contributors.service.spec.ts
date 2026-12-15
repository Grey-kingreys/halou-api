import { JwtService } from '@nestjs/jwt';
import { Test } from '@nestjs/testing';
import { AppConfigService } from '../config/app-config.service';
import { Prisma } from '../generated/prisma/client';
import { PrismaService } from '../prisma/prisma.service';
import { ContributorsService } from './contributors.service';
import { RegisterContributorDto } from './dto/register-contributor.dto';

const dto: RegisterContributorDto = {
  id: '5f0c6a3e-8d0b-4f7e-9a51-2c4d8e6b1a90',
  language: 'PULAR',
  region: 'Labe',
  ageRange: 'AGE_25_34',
  gender: 'FEMALE',
  consentVersion: 'v1',
  consentedAt: new Date('2026-12-15T08:00:00Z'),
};

const stored = {
  ...dto,
  createdAt: new Date('2026-12-15T08:00:01Z'),
  updatedAt: new Date('2026-12-15T08:00:01Z'),
};

describe('ContributorsService.register', () => {
  let service: ContributorsService;
  let contributor: {
    findUnique: jest.Mock;
    findUniqueOrThrow: jest.Mock;
    create: jest.Mock;
  };
  let jwt: { signAsync: jest.Mock };

  beforeEach(async () => {
    contributor = {
      findUnique: jest.fn(),
      findUniqueOrThrow: jest.fn(),
      create: jest.fn(),
    };
    jwt = { signAsync: jest.fn().mockResolvedValue('signed.jwt.token') };

    const moduleRef = await Test.createTestingModule({
      providers: [
        ContributorsService,
        { provide: PrismaService, useValue: { contributor } },
        { provide: JwtService, useValue: jwt },
        {
          provide: AppConfigService,
          useValue: { contributorJwtExpiresIn: '365d' },
        },
      ],
    }).compile();

    service = moduleRef.get(ContributorsService);
  });

  it('creates the contributor on first call and returns a CONTRIBUTOR token', async () => {
    contributor.findUnique.mockResolvedValue(null);
    contributor.create.mockResolvedValue(stored);

    const session = await service.register(dto);

    expect(contributor.create).toHaveBeenCalledWith({ data: dto });
    expect(jwt.signAsync).toHaveBeenCalledWith(
      { sub: dto.id, role: 'CONTRIBUTOR' },
      { expiresIn: '365d' },
    );
    expect(session).toEqual({
      accessToken: 'signed.jwt.token',
      tokenType: 'Bearer',
      expiresIn: '365d',
      contributor: stored,
    });
  });

  it('returns the existing contributor, unchanged, when the UUID is replayed', async () => {
    contributor.findUnique.mockResolvedValue(stored);

    const session = await service.register({ ...dto, region: 'Conakry' });

    expect(contributor.create).not.toHaveBeenCalled();
    expect(session.contributor).toBe(stored);
    expect(session.accessToken).toBe('signed.jwt.token');
  });

  it('reads the winner row when a concurrent registration hits the unique key', async () => {
    contributor.findUnique.mockResolvedValue(null);
    contributor.create.mockRejectedValue(
      new Prisma.PrismaClientKnownRequestError('Unique constraint failed', {
        code: 'P2002',
        clientVersion: 'test',
      }),
    );
    contributor.findUniqueOrThrow.mockResolvedValue(stored);

    const session = await service.register(dto);

    expect(contributor.findUniqueOrThrow).toHaveBeenCalledWith({
      where: { id: dto.id },
    });
    expect(session.contributor).toBe(stored);
  });

  it('propagates any other database error', async () => {
    contributor.findUnique.mockResolvedValue(null);
    contributor.create.mockRejectedValue(new Error('database down'));

    await expect(service.register(dto)).rejects.toThrow('database down');
    expect(jwt.signAsync).not.toHaveBeenCalled();
  });
});
