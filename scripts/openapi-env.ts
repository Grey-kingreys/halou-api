// Placeholder environment for the OpenAPI export, imported before AppModule
// so that env validation passes without a .env file. Values are overwritten
// on purpose: the export must never depend on, or reach, a real database.
// Port 1 is unroutable, so an accidental connection fails at once.
Object.assign(process.env, {
  NODE_ENV: 'development',
  DATABASE_URL: 'postgresql://openapi:openapi@127.0.0.1:1/openapi',
  CORS_ORIGIN: 'http://localhost',
  JWT_SECRET: 'openapi-export-placeholder-secret-0000',
  JWT_EXPIRES_IN: '1h',
  CONTRIBUTOR_JWT_EXPIRES_IN: '1h',
  STORAGE_DIR: './storage',
  STORAGE_PUBLIC_URL: 'http://localhost/files',
});
