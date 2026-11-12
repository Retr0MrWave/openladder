<script lang="ts" module>
	/** The largest score the API takes (`TeamScoreIn`). */
	export const MAX_SCORE = 2_147_483_647;
</script>

<script lang="ts">
	import Minus from '@lucide/svelte/icons/minus';
	import Plus from '@lucide/svelte/icons/plus';
	import Field from '#lib/ui/Field.svelte';
	import NumberInput from '#lib/ui/NumberInput.svelte';

	type Props = {
		/** "Team 1 score". */
		label: string;
		/** The draft text; the form checks it on submit. */
		value?: string;
		errors?: readonly string[];
		/** The form's last score: its keyboard says "done" instead of "next". */
		last?: boolean;
		/** Enter in any score but the last moves on, instead of submitting. */
		onnext?: () => void;
		ref?: HTMLInputElement | null;
	};

	let {
		label,
		value = $bindable(''),
		errors = [],
		last = false,
		onnext,
		ref = $bindable(null)
	}: Props = $props();

	/** The typed score, or 0 when the text isn't one, so the steppers always work. */
	function current() {
		const typed = Number.parseInt(value, 10);
		return Number.isFinite(typed) ? typed : 0;
	}

	/** Never below 0. */
	function step(by: number) {
		value = String(Math.min(MAX_SCORE, Math.max(0, current() + by)));
	}

	function keydown(event: KeyboardEvent) {
		if (event.key !== 'Enter' || last || !onnext) return;
		event.preventDefault();
		onnext();
	}

	// The steppers are for touch: a keyboard types the score, so they stay out of the tab order
	const stepper =
		'grid min-h-12 min-w-12 place-items-center rounded-lg border border-control bg-surface text-ink active:opacity-80';
</script>

<Field {label} {errors}>
	<!-- Steppers beside the score, or under it when the card is too narrow, as at large text -->
	<div class="@container">
		<div class="grid grid-cols-2 gap-2 @min-[14rem]:grid-cols-[auto_minmax(0,1fr)_auto]">
			<NumberInput
				bind:value
				bind:ref
				scale="score"
				enterkeyhint={last ? 'done' : 'next'}
				onkeydown={keydown}
				class="col-span-2 @min-[14rem]:col-span-1 @min-[14rem]:col-start-2 @min-[14rem]:row-start-1"
			/>
			<button
				type="button"
				tabindex="-1"
				aria-label="Decrease {label}"
				class={[stepper, '@min-[14rem]:col-start-1 @min-[14rem]:row-start-1']}
				onclick={() => step(-1)}
			>
				<Minus class="size-6" />
			</button>
			<button
				type="button"
				tabindex="-1"
				aria-label="Increase {label}"
				class={[stepper, '@min-[14rem]:col-start-3 @min-[14rem]:row-start-1']}
				onclick={() => step(1)}
			>
				<Plus class="size-6" />
			</button>
		</div>
	</div>
</Field>
