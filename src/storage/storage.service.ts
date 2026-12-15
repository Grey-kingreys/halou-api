import { Readable } from 'node:stream';

/** Injection token of the active StorageService implementation. */
export const STORAGE_SERVICE = Symbol('STORAGE_SERVICE');

/**
 * File storage for audio recordings and mission images. Inject it with
 * `@Inject(STORAGE_SERVICE)`; the implementation (local disk today, S3 later)
 * is chosen in StorageModule.
 */
export interface StorageService {
  /** Stores `body` under `key`, replacing any existing file. */
  put(key: string, body: Buffer, contentType: string): Promise<void>;
  /** Opens a read stream; rejects with NotFoundException if the key is unknown. */
  getStream(key: string): Promise<Readable>;
  /** Deletes the file; does nothing if the key is unknown. */
  delete(key: string): Promise<void>;
  /** URL a client can use to fetch the file. */
  url(key: string): string;
}
