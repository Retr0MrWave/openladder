import type { LiveSource } from './source.ts';
import { liveSocket } from './socket.svelte.ts';

/** The app's push source: the WebSocket to the server (#25). */
export const live: LiveSource = liveSocket;
