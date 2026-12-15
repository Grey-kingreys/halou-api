/**
 * Roles carried by a JWT. ADMIN and COLLABORATOR are web accounts
 * (AdminRole in the Prisma schema); CONTRIBUTOR is a mobile app user.
 */
export enum Role {
  ADMIN = 'ADMIN',
  COLLABORATOR = 'COLLABORATOR',
  CONTRIBUTOR = 'CONTRIBUTOR',
}
