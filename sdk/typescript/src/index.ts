import { spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';

export type Language = 'blood' | 'python' | 'javascript' | 'typescript' | 'bash';
export interface Result {
  phase: 'setup' | 'compile' | 'execution';
  exitCode: number;
  stdout: string;
  stderr: string;
  timedOut: boolean;
  truncated: boolean;
}
export interface Options {
  binary?: string;
  network?: false;
  ttlSeconds?: number;
  languages?: readonly Language[];
  browser?: boolean;
}

// Metadata has a private pipe. Never interpret untrusted stdout/stderr as status.
function invoke(binary: string, args: string[], input = '', signal?: AbortSignal): Promise<Result> {
  return new Promise((resolve, reject) => {
    const child = spawn(binary, args, {
      stdio: ['pipe', 'pipe', 'pipe', 'pipe'],
      env: { PATH: process.env.PATH, BLOOD_SANDBOX_REPORT: '1' },
      timeout: 40000,
      signal,
    });
    const out: Buffer[] = [], err: Buffer[] = [], status: Buffer[] = [];
    let total = 0;
    const collect = (chunks: Buffer[]) => (chunk: Buffer) => {
      total += chunk.length;
      if (total > 1048576 + 16384) {
        child.kill();
        reject(new Error('CLI exceeded output budget'));
      } else chunks.push(chunk);
    };
    child.stdout.on('data', collect(out));
    child.stderr.on('data', collect(err));
    child.stdio[3]?.on('data', collect(status));
    child.once('error', reject);
    child.stdin.on('error', (e: NodeJS.ErrnoException) => {
      if (e.code !== 'EPIPE') reject(e);
    });
    child.once('close', (exitCode, reason) => {
      if (exitCode === null) return reject(new Error('sandbox CLI stopped: ' + reason));
      const report = Buffer.concat(status).toString();
      const timedOut = report === 'timeout';
      const truncated = report === 'truncated';
      resolve({
        exitCode, timedOut, truncated,
        phase: report === 'compile' ? 'compile' :
          report === 'execution' || timedOut || truncated ? 'execution' : 'setup',
        stdout: Buffer.concat(out).toString(),
        stderr: Buffer.concat(err).toString(),
      });
    });
    child.stdin.end(input);
  });
}

export class Sandbox {
  readonly name: string;
  readonly #binary: string;
  #destroying?: Promise<void>;

  private constructor(name: string, binary: string) {
    this.name = name;
    this.#binary = binary;
  }

  static async create(options: Options = {}): Promise<Sandbox> {
    if (options.network !== undefined && options.network !== false) throw new Error('offline only');
    const ttl = options.ttlSeconds ?? 600;
    if (!Number.isInteger(ttl) || ttl < 1 || ttl > 3600) throw new RangeError('ttlSeconds must be 1..3600');
    const name = randomUUID().replaceAll('-', '');
    const binary = options.binary ?? 'blood-sandbox';
    const args = ['create', '--name', name, '--ttl', ttl + 's'];
    if (options.languages !== undefined) {
      const allowed = new Set(['blood', 'python', 'javascript', 'typescript', 'bash']);
      if (!Array.isArray(options.languages) || options.languages.some(lang => !allowed.has(lang))) {
        throw new TypeError('unsupported language');
      }
      args.push('--languages', [...new Set(options.languages)].join(',') || 'none');
    }
    if (options.browser !== undefined && typeof options.browser !== 'boolean') {
      throw new TypeError('browser must be boolean');
    }
    if (options.browser) args.push('--browser');
    const result = await invoke(binary, args);
    if (result.exitCode !== 0) throw new Error(result.stderr || 'create failed');
    return new Sandbox(name, binary);
  }

  async runCode(source: string, options: { language: Language; signal?: AbortSignal }): Promise<Result> {
    if (Buffer.byteLength(source) > 16383) throw new RangeError('source exceeds 16383 bytes');
    return this.#run(['--lang', options.language, '-'], source, options.signal);
  }

  async exec(argv: readonly string[], options: { signal?: AbortSignal } = {}): Promise<Result> {
    if (!argv[0]) throw new Error('missing guest command');
    return this.#run(['--', ...argv], '', options.signal);
  }

  async #run(args: string[], source: string, signal?: AbortSignal): Promise<Result> {
    if (this.#destroying) throw new Error('sandbox destroyed');
    signal?.throwIfAborted();
    try {
      const result = await invoke(this.#binary, ['exec', this.name, ...args], source, signal);
      if (result.timedOut || result.truncated) await this.destroy();
      return result;
    } catch (error) {
      await this.destroy();
      throw error;
    }
  }

  destroy(): Promise<void> {
    return this.#destroying ??= this.#destroy().catch(error => {
      this.#destroying = undefined;
      throw error;
    });
  }

  async #destroy(): Promise<void> {
    const result = await invoke(this.#binary, ['destroy', this.name]);
    if (result.exitCode !== 0) throw new Error(result.stderr || 'destroy failed');
  }
}
