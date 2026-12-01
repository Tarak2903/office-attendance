import { Injectable, signal } from '@angular/core';
import { Amplify } from 'aws-amplify';

export interface AppConfig {
  region: string;
  userPoolId: string;
  userPoolClientId: string;
  apiUrl: string;
  appName: string;
  officeTz: string;
}

const REQUIRED: (keyof AppConfig)[] = ['region', 'userPoolId', 'userPoolClientId', 'apiUrl', 'officeTz'];

/** Loads /config.json (generated at deploy time from stack outputs) and configures Amplify. */
@Injectable({ providedIn: 'root' })
export class ConfigService {
  private readonly _config = signal<AppConfig | null>(null);
  readonly loaded = this._config.asReadonly();

  get config(): AppConfig {
    const value = this._config();
    if (!value) throw new Error('Config not loaded');
    return value;
  }

  async load(fetchFn: typeof fetch = fetch): Promise<AppConfig> {
    const res = await fetchFn('/config.json', { cache: 'no-store' });
    if (!res.ok) throw new Error(`Could not load /config.json (${res.status})`);
    const raw = (await res.json()) as Partial<AppConfig>;
    const missing = REQUIRED.filter((k) => !raw[k]);
    if (missing.length) throw new Error(`config.json is missing: ${missing.join(', ')}`);
    const config: AppConfig = { ...(raw as AppConfig), appName: raw.appName || 'Office Attendance' };
    Amplify.configure({
      Auth: {
        Cognito: {
          userPoolId: config.userPoolId,
          userPoolClientId: config.userPoolClientId,
          loginWith: { username: true },
        },
      },
    });
    this._config.set(config);
    return config;
  }

  /** For tests. */
  setForTesting(config: AppConfig): void {
    this._config.set(config);
  }
}
