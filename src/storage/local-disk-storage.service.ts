import { Injectable, NotFoundException } from '@nestjs/common';
import { createReadStream } from 'node:fs';
import { mkdir, rm, stat, writeFile } from 'node:fs/promises';
import { dirname, resolve, sep } from 'node:path';
import { Readable } from 'node:stream';
import { AppConfigService } from '../config/app-config.service';
import { StorageService } from './storage.service';

/** StorageService backed by a local folder (STORAGE_DIR), for development. */
@Injectable()
export class LocalDiskStorageService implements StorageService {
  private readonly root: string;
  private readonly publicUrl: string;

  constructor(config: AppConfigService) {
    this.root = resolve(config.storageDir);
    this.publicUrl = config.storagePublicUrl.replace(/\/+$/, '');
  }

  // The content type is not needed on disk; S3 will set it as object metadata.
  async put(key: string, body: Buffer): Promise<void> {
    const path = this.pathFor(key);
    await mkdir(dirname(path), { recursive: true });
    await writeFile(path, body);
  }

  async getStream(key: string): Promise<Readable> {
    const path = this.pathFor(key);
    try {
      await stat(path);
    } catch {
      throw new NotFoundException(`No stored file for key "${key}"`);
    }
    return createReadStream(path);
  }

  async delete(key: string): Promise<void> {
    await rm(this.pathFor(key), { force: true });
  }

  // TODO(API-06): nothing serves STORAGE_PUBLIC_URL yet; decide between an
  // authenticated streaming route and signed URLs (S3) before the mobile
  // validation screen plays audio.
  url(key: string): string {
    return `${this.publicUrl}/${key.split('/').map(encodeURIComponent).join('/')}`;
  }

  /** Resolves a key inside the storage root and rejects path traversal. */
  private pathFor(key: string): string {
    const path = resolve(this.root, key);
    if (!path.startsWith(this.root + sep)) {
      throw new Error(`Storage key escapes the storage root: "${key}"`);
    }
    return path;
  }
}
