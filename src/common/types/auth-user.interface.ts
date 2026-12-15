import { Request } from 'express';
import { Role } from './role.enum';

/** JWT payload, attached to the request by JwtAuthGuard. */
export interface AuthUser {
  /** AdminUser id for web accounts, Contributor id for contributors. */
  sub: string;
  role: Role;
}

export interface AuthenticatedRequest extends Request {
  user?: AuthUser;
}
