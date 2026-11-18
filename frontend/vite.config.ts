import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'vitest/config';
import { playwright } from '@vitest/browser-playwright';
import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';

// The Django dev server (`uv run honcho -f Procfile.dev start`)
const django = 'http://127.0.0.1:8000';

export default defineConfig({
	plugins: [
		tailwindcss(),
		sveltekit({
			compilerOptions: {
				// Force runes mode for the project, except for libraries. Can be removed in svelte 6.
				runes: ({ filename }) =>
					filename.split(/[/\\]/).includes('node_modules') ? undefined : true
			},
			// Build a single-page app: every route is served by the fallback page. `precompress`
			// writes .br and .gz copies of each file, which Django's WhiteNoise serves as they are
			adapter: adapter({ fallback: '200.html', precompress: true })
		})
	],
	server: {
		// Forward these to Django, so the app and the API share an origin (session cookie, CSRF).
		// Use the object form: the string shorthand sets `changeOrigin`, which rewrites the Host
		// header and makes Django's CSRF origin check reject every POST.
		proxy: {
			'/api': { target: django },
			'/admin': { target: django },
			// The admin's CSS and JavaScript
			'/static': { target: django },
			// Live updates. The kept Host header equals the page's origin, which the socket checks
			'/ws': { target: django, ws: true }
		}
	},
	test: {
		expect: { requireAssertions: true },
		projects: [
			{
				extends: './vite.config.ts',
				test: {
					name: 'client',
					browser: {
						enabled: true,
						provider: playwright(),
						instances: [{ browser: 'chromium', headless: true }]
					},
					include: ['src/**/*.svelte.{test,spec}.{js,ts}'],
					exclude: ['src/lib/server/**']
				}
			},

			{
				extends: './vite.config.ts',
				test: {
					name: 'server',
					environment: 'node',
					include: ['src/**/*.{test,spec}.{js,ts}'],
					exclude: ['src/**/*.svelte.{test,spec}.{js,ts}']
				}
			}
		]
	}
});
