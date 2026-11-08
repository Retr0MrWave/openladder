import { afterEach, describe, expect, it, vi } from 'vitest';
import { DEFAULT_SOURCE_URL, sourceUrl } from './source';

describe('sourceUrl', () => {
	afterEach(() => void vi.unstubAllEnvs());

	it("is this project's repository by default", () => {
		expect(sourceUrl()).toBe('https://github.com/Retr0MrWave/openladder');
		expect(DEFAULT_SOURCE_URL).toBe('https://github.com/Retr0MrWave/openladder');
	});

	it('follows VITE_SOURCE_URL', () => {
		vi.stubEnv('VITE_SOURCE_URL', 'https://example.org/fork');
		expect(sourceUrl()).toBe('https://example.org/fork');
	});

	it('ignores an empty VITE_SOURCE_URL', () => {
		vi.stubEnv('VITE_SOURCE_URL', '');
		expect(sourceUrl()).toBe(DEFAULT_SOURCE_URL);
	});
});
