/**
 * The typed API client. Paths are the schema's full paths, so they equal the URLs the browser
 * calls, and app code imports the API's types from here, never from `generated/`.
 *
 *     const result = await run(api.GET('/api/v1/games/{game_id}', { params: { path: { game_id } } }));
 */
import createClient from 'openapi-fetch';
import type { paths } from './generated/schema.d.ts';
import { transport } from './transport.ts';

export type * from './generated/schema.d.ts';

export const api = createClient<paths>({
	baseUrl: '',
	fetch: transport,
	credentials: 'same-origin'
});

export type ApiClient = typeof api;
