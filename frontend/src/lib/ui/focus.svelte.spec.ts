import { afterEach, describe, expect, it } from 'vitest';
import { focusAfterSwap } from './focus';

function add(html: string) {
	const template = document.createElement('template');
	template.innerHTML = html;
	return document.body.appendChild(template.content.firstElementChild as HTMLElement);
}

describe('focusAfterSwap', () => {
	afterEach(() => {
		document.querySelectorAll('[data-spec]').forEach((element) => element.remove());
	});

	it('focuses the target', async () => {
		const button = add('<button data-spec>Stop</button>');
		await focusAfterSwap(button);
		expect(document.activeElement).toBe(button);
	});

	it('looks a target up once the swap has rendered', async () => {
		let button: HTMLElement | null = null;
		const done = focusAfterSwap(() => button);
		button = add('<button data-spec>Stop</button>');
		await done;
		expect(document.activeElement).toBe(button);
	});

	it('falls back to the page h1 when the target has gone', async () => {
		const heading = add('<h1 data-spec tabindex="-1">Home</h1>');
		const button = add('<button data-spec>Stop</button>');
		button.remove();
		await focusAfterSwap(button);
		expect(document.activeElement).toBe(heading);
	});

	it('falls back to the page h1 without a target', async () => {
		const heading = add('<h1 data-spec tabindex="-1">Home</h1>');
		await focusAfterSwap();
		expect(document.activeElement).toBe(heading);
	});

	it('falls back to #content without an h1', async () => {
		const content = add('<main data-spec id="content" tabindex="-1"></main>');
		await focusAfterSwap(null);
		expect(document.activeElement).toBe(content);
	});

	it('skips a heading that cannot take focus', async () => {
		add('<h1 data-spec>Home</h1>');
		const content = add('<main data-spec id="content" tabindex="-1"></main>');
		await focusAfterSwap();
		expect(document.activeElement).toBe(content);
	});
});
