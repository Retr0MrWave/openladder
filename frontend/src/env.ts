import { defineEnvVars } from '@sveltejs/kit/env';

const SOURCE_URL = 'https://github.com/Retr0MrWave/openladder';

/**
 * Build-time settings, read from the environment or `frontend/.env` when the app is built, and
 * imported from `$app/env/public`.
 */
export const variables = defineEnvVars({
	PUBLIC_SOURCE_URL: {
		public: true,
		static: true,
		description:
			'The "Source code" link. A modified copy must point it at its own source (AGPL section 13).',
		schema: (value) => value || SOURCE_URL
	}
});
