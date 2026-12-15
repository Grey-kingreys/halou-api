import {
  Injectable,
  NotFoundException,
  UnauthorizedException,
} from '@nestjs/common';
import { JwtService } from '@nestjs/jwt';
import { compare } from 'bcryptjs';
import { AppConfigService } from '../config/app-config.service';
import { AuthUser } from '../common/types/auth-user.interface';
import { Role } from '../common/types/role.enum';
import { AdminUser } from '../generated/prisma/client';
import { PrismaService } from '../prisma/prisma.service';
import { AdminUserDto } from './dto/admin-user.dto';
import { LoginDto } from './dto/login.dto';
import { LoginResponseDto } from './dto/login-response.dto';

@Injectable()
export class AuthService {
  constructor(
    private readonly prisma: PrismaService,
    private readonly jwt: JwtService,
    private readonly config: AppConfigService,
  ) {}

  async login({ email, password }: LoginDto): Promise<LoginResponseDto> {
    const user = await this.prisma.adminUser.findUnique({
      where: { email: email.toLowerCase() },
    });
    // Same message for unknown email and wrong password: no account probing.
    if (!user || !(await compare(password, user.passwordHash))) {
      throw new UnauthorizedException('Invalid email or password');
    }

    const payload: AuthUser = { sub: user.id, role: Role[user.role] };
    return {
      accessToken: await this.jwt.signAsync(payload),
      tokenType: 'Bearer',
      expiresIn: this.config.jwtExpiresIn,
      user: this.toDto(user),
    };
  }

  async me(userId: string): Promise<AdminUserDto> {
    const user = await this.prisma.adminUser.findUnique({
      where: { id: userId },
    });
    if (!user) {
      throw new NotFoundException(`Web account ${userId} no longer exists`);
    }
    return this.toDto(user);
  }

  private toDto(user: AdminUser): AdminUserDto {
    return {
      id: user.id,
      email: user.email,
      role: user.role,
      displayName: user.displayName,
    };
  }
}
