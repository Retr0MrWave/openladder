import { afterEach, describe, expect, it, vi } from 'vitest';
import { messages } from '#lib/api/messages.ts';
import { handleError } from './hooks.client.ts';

type Input = Parameters<typeof handleError>[0];

const caught = (input: Pick<Input, 'kind' | 'error'>) =>
	handleError({ ...input, event: {} } as Input);

afterEach(() => vi.restoreAllMocks());

describe('handleError', () => {
	it("keeps our own errors' copy and code", () => {
		const error = { status: 404, message: messages.not_found, code: 'not_found' as const };
		expect(caught({ kind: 'app', error })).toBeUndefined();
	});

	it("gives Kit's own 404s the not-found copy", () => {
		const error = { status: 404, message: 'Not Found' };
		expect(caught({ kind: 'framework', error })).toEqual({
			message: messages.not_found,
			code: 'not_found'
		});
	});

	it('gives anything unexpected generic copy, and logs it', () => {
		const log = vi.spyOn(console, 'error').mockImplementation(() => {});
		const thrown = new Error('boom');
		expect(caught({ kind: 'unknown', error: thrown })).toEqual({
			message: messages.server,
			code: 'server'
		});
		expect(log).toHaveBeenCalledWith(thrown);
	});
});
