import type { ErrorCode } from '#lib/api/generated/schema.d.ts';
import type { ClientCode } from '#lib/api/result.ts';

// See https://svelte.dev/docs/kit/types#app.d.ts
// for information about these interfaces
declare global {
	namespace App {
		interface Error {
			status: number;
			message: string;
			code?: ErrorCode | ClientCode; // the error pages choose their copy from it
		}
		// interface Locals {}
		// interface PageData {}
		// interface PageState {}
		// interface Platform {}
	}
}

export {};
