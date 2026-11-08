import { announce } from './announce.svelte.ts';
import type { Tone } from './Badge.svelte';

export const TOAST_MS = 5000;
export const MAX_TOASTS = 3;

export type ToastAction = { label: string; onclick: () => void };
export type ToastOptions = { tone?: Tone; action?: ToastAction };

type Countdown = { remaining: number; startedAt: number; timer?: ReturnType<typeof setTimeout> };

export type Toast = {
	id: number;
	message: string;
	tone: Tone;
	action?: ToastAction;
	countdown: Countdown;
};

/** The toasts on screen, each with a countdown that stops while the user is on the toasts. */
export class Toasts {
	items = $state.raw<Toast[]>([]);
	#nextId = 1;
	#paused = false;

	show(message: string, { tone = 'neutral', action }: ToastOptions = {}): number {
		const countdown = { remaining: TOAST_MS, startedAt: 0 };
		const item: Toast = { id: this.#nextId++, message, tone, action, countdown };

		for (const { id } of this.items.slice(0, this.items.length - MAX_TOASTS + 1))
			this.dismiss(id);
		this.items = [...this.items, item];
		if (!this.#paused) this.#run(item);

		announce(message, tone === 'danger' ? 'assertive' : 'polite');
		return item.id;
	}

	dismiss(id: number) {
		clearTimeout(this.items.find((item) => item.id === id)?.countdown.timer);
		this.items = this.items.filter((item) => item.id !== id);
	}

	/** Stops every countdown, keeping what is left of it. */
	pause() {
		if (this.#paused) return;
		this.#paused = true;
		for (const { countdown } of this.items) {
			clearTimeout(countdown.timer);
			countdown.remaining -= performance.now() - countdown.startedAt;
		}
	}

	resume() {
		if (!this.#paused) return;
		this.#paused = false;
		for (const item of this.items) this.#run(item);
	}

	clear() {
		for (const { id } of this.items) this.dismiss(id);
	}

	#run({ id, countdown }: Toast) {
		countdown.startedAt = performance.now();
		countdown.timer = setTimeout(() => this.dismiss(id), countdown.remaining);
	}
}

export const toasts = new Toasts();

/** Confirms the user's own action. Never the only place for something they must act on. */
export function toast(message: string, options?: ToastOptions): number {
	return toasts.show(message, options);
}
