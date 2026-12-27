import test from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { Sandbox } from '../dist/index.js';

const binary = fileURLToPath(new URL('../../../.build/blood-sandbox', import.meta.url));

test('offline only', async () => {
  await assert.rejects(Sandbox.create({ binary, network: true }), /offline/);
});

test('real VM: compile failure, corrected retry and independent streams', async () => {
  const vm = await Sandbox.create({ binary, network: false, languages: ['blood', 'python', 'javascript', 'typescript', 'bash'] });
  try {
    const boot = await vm.exec(['cat', '/proc/sys/kernel/random/boot_id']);
    assert.match(boot.stdout, /^[a-f0-9-]{36}\n$/);
    const broken = await vm.runCode('namespace app\npub fn main( {', { language: 'blood' });
    assert.equal(broken.phase, 'compile');
    assert.notEqual(broken.exitCode, 0);
    assert.match(broken.stderr, /main.blood/);
    for (const [language, source] of [
      ['blood', 'namespace app\npub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } { std.sys.Stdio.write_out("42")? }'],
      ['python', 'print(42)'], ['javascript', 'console.log(42)'],
      ['typescript', 'const n: number = 42; console.log(n)'], ['bash', 'echo 42'],
    ]) {
      const result = await vm.runCode(source, { language });
      assert.equal(result.phase, 'execution', result.stderr);
      assert.equal(result.exitCode, 0, result.stderr);
      assert.equal(result.stdout.trim(), '42');
    }
    assert.equal((await vm.exec(['cat', '/proc/sys/kernel/random/boot_id'])).stdout, boot.stdout);
    const fake = await vm.exec(['sh', '-c', 'echo "sandbox: compile failed" >&2; exit 125']);
    assert.equal(fake.phase, 'execution');
    assert.equal(fake.exitCode, 125);
    assert.equal(fake.stderr, 'sandbox: compile failed\n');
  } finally {
    await Promise.all([vm.destroy(), vm.destroy()]);
  }
  await assert.rejects(vm.exec(['id']), /destroyed/);
});

test('runtime options apply for the entire session', async () => {
  await assert.rejects(Sandbox.create({ binary, languages: ['python,bash'] }), /unsupported/);
  await assert.rejects(Sandbox.create({ binary, browser: 'false' }), /boolean/);
  const vm = await Sandbox.create({ binary, languages: [], browser: true });
  try {
    assert.equal((await vm.exec(['blood', '--version'])).exitCode, 127);
    const disabled = await vm.runCode('print(42)', { language: 'python' });
    assert.equal(disabled.phase, 'setup');
    assert.equal(disabled.exitCode, 64);
    const page = await vm.exec(['blood-browser', 'markdown', '--html', '<h1>Hi</h1>', '-o', '-']);
    assert.equal(page.stdout.trim(), '# Hi');
  } finally {
    await vm.destroy();
  }
});

test('resource failures close the session', async () => {
  for (const [command, flag] of [[['yes'], 'truncated'], [['sleep', '20'], 'timedOut']]) {
    const vm = await Sandbox.create({ binary });
    try {
      const result = await vm.exec(command);
      assert.equal(result[flag], true, result.stderr);
      assert.ok(Buffer.byteLength(result.stdout) <= 1048576);
    } finally {
      await vm.destroy();
    }
  }
});

test('cancelling a silent job releases its VM', async () => {
  const vm = await Sandbox.create({ binary });
  try {
    const start = performance.now();
    await assert.rejects(vm.exec(['sleep', '30'], { signal: AbortSignal.timeout(300) }), { name: 'AbortError' });
    assert.ok(performance.now() - start < 5000);
  } finally {
    await vm.destroy();
  }
});
