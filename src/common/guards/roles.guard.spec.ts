import { ExecutionContext, ForbiddenException } from '@nestjs/common';
import { Reflector } from '@nestjs/core';
import { IS_PUBLIC_KEY } from '../decorators/public.decorator';
import { ROLES_KEY } from '../decorators/roles.decorator';
import { AuthUser } from '../types/auth-user.interface';
import { Role } from '../types/role.enum';
import { RolesGuard } from './roles.guard';

function contextFor(user?: AuthUser): ExecutionContext {
  return {
    getHandler: () => () => undefined,
    getClass: () => class {},
    switchToHttp: () => ({ getRequest: () => ({ user }) }),
  } as unknown as ExecutionContext;
}

describe('RolesGuard', () => {
  let reflector: Reflector;
  let guard: RolesGuard;

  const withMetadata = (metadata: { roles?: Role[]; isPublic?: boolean }) => {
    jest
      .spyOn(reflector, 'getAllAndOverride')
      .mockImplementation((key: unknown) => {
        if (key === ROLES_KEY) return metadata.roles;
        if (key === IS_PUBLIC_KEY) return metadata.isPublic;
        return undefined;
      });
  };

  beforeEach(() => {
    reflector = new Reflector();
    guard = new RolesGuard(reflector);
  });

  it('allows a public route without a user', () => {
    withMetadata({ isPublic: true, roles: [Role.ADMIN] });
    expect(guard.canActivate(contextFor())).toBe(true);
  });

  it('allows any authenticated user when no role is required', () => {
    withMetadata({});
    expect(
      guard.canActivate(contextFor({ sub: 'u1', role: Role.CONTRIBUTOR })),
    ).toBe(true);
  });

  it('allows a user holding one of the required roles', () => {
    withMetadata({ roles: [Role.ADMIN, Role.COLLABORATOR] });
    expect(
      guard.canActivate(contextFor({ sub: 'u1', role: Role.COLLABORATOR })),
    ).toBe(true);
  });

  it('rejects a user without the required role', () => {
    withMetadata({ roles: [Role.ADMIN] });
    expect(() =>
      guard.canActivate(contextFor({ sub: 'u1', role: Role.CONTRIBUTOR })),
    ).toThrow(ForbiddenException);
  });

  it('rejects a request without a user on a protected route', () => {
    withMetadata({ roles: [Role.CONTRIBUTOR] });
    expect(() => guard.canActivate(contextFor())).toThrow(ForbiddenException);
  });
});
