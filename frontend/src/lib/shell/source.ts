/** This project's repository: where the "Source code" link points by default. */
export const DEFAULT_SOURCE_URL = 'https://github.com/Retr0MrWave/openladder';

/**
 * Where the "Source code" link points, set when the app is built:
 * `VITE_SOURCE_URL=https://example.org/my-fork pnpm build`. Whoever runs a modified copy for others
 * must offer them its source (AGPL section 13), so a fork points this at its own code.
 */
export function sourceUrl(): string {
	const configured: unknown = import.meta.env.VITE_SOURCE_URL;
	return typeof configured === 'string' && configured !== '' ? configured : DEFAULT_SOURCE_URL;
}

/** Whether `url` is on GitHub, so the link can show GitHub's mark. */
export function isGitHub(url: string): boolean {
	try {
		return new URL(url).hostname === 'github.com';
	} catch {
		return false;
	}
}
