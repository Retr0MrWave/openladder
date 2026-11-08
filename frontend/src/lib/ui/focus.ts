import { tick } from 'svelte';

type Target = HTMLElement | null | undefined;

/**
 * Moves focus after an action removed or replaced the control that had it, because the browser
 * would otherwise drop it to <body>. Pass a function when the target only exists once the swap has
 * rendered. Falls back to the page's `h1`, then to `#content`, which both take `tabindex="-1"`.
 */
export async function focusAfterSwap(target?: Target | (() => Target)): Promise<void> {
	await tick();
	const wanted = typeof target === 'function' ? target() : target;
	const candidates = [
		wanted,
		document.querySelector<HTMLElement>('h1'),
		document.getElementById('content')
	];
	for (const element of candidates) {
		element?.focus();
		if (element && document.activeElement === element) return;
	}
}
