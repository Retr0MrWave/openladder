import type { Page } from '$app/state';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import { refreshAll } from '#lib/testing/app-navigation.ts';
import { resetAppState, setPage } from '#lib/testing/app-state.svelte.ts';
import AppError from './(app)/+error.svelte';
import RootError from './+error.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

/** The page Kit shows for an error with `code` on `routeId`. */
function failed(status: number, code: App.Error['code'], routeId: string | null = null) {
	setPage({
		status,
		error: { status, message: 'from the load', code },
		route: { id: routeId as Page['route']['id'] }
	});
}

const heading = () => page.getByRole('heading', { level: 1 });
const link = (name: string) => page.getByRole('link', { name, exact: true });

afterEach(() => {
	resetAppState();
	vi.clearAllMocks();
});

describe('the error page outside the shell', () => {
	it("says it can't reach the server, and tries again", async () => {
		failed(503, 'network');
		await render(RootError);

		await expect.element(heading()).toHaveTextContent("Can't reach OpenLadder");
		expect(document.title).toBe("Can't reach OpenLadder · OpenLadder");
		await page.getByRole('button', { name: 'Try again' }).click();
		expect(refreshAll).toHaveBeenCalledOnce();
		await expect.element(link('Home')).toHaveAttribute('href', '/');
	});

	it('is generic for anything unexpected', async () => {
		failed(500, 'server');
		await render(RootError);
		await expect.element(heading()).toHaveTextContent('Something went wrong');
		await expect.element(page.getByRole('button', { name: 'Try again' })).toBeVisible();
	});
});

describe('the error page inside the shell', () => {
	it("names what's missing, with the way back", async () => {
		failed(404, 'not_found', '/(app)/matches/[match_id=id]');
		await render(AppError);

		await expect.element(heading()).toHaveTextContent("We couldn't find that match");
		await expect
			.element(page.getByText("It doesn't exist, or you're not playing in it."))
			.toBeVisible();
		await expect.element(link('Match history')).toHaveAttribute('href', '/history');
		await expect.element(link('Home')).toHaveAttribute('href', '/');
		await expect
			.element(page.getByRole('button', { name: 'Try again' }))
			.not.toBeInTheDocument();
		expect(document.title).toBe("We couldn't find that match · OpenLadder");
	});

	it("says a page doesn't exist", async () => {
		failed(404, 'not_found', '/(app)/[...rest]');
		await render(AppError);
		await expect.element(heading()).toHaveTextContent("We couldn't find that page");
	});

	it("says it can't reach the server, and tries again", async () => {
		failed(503, 'network', '/(app)/history');
		await render(AppError);
		await page.getByRole('button', { name: 'Try again' }).click();
		expect(refreshAll).toHaveBeenCalledOnce();
	});
});
