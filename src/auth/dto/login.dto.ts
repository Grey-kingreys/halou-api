import { ApiProperty } from '@nestjs/swagger';
import { IsEmail, IsString, MinLength } from 'class-validator';

export class LoginDto {
  @ApiProperty({ example: 'admin@kumakaan.local' })
  @IsEmail()
  email: string;

  @ApiProperty({ example: 'dev-admin-password', minLength: 8 })
  @IsString()
  @MinLength(8)
  password: string;
}
