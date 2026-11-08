<script lang="ts" module>
	import { getContext } from 'svelte';

	const CONTEXT = Symbol('field');

	type FieldContext = {
		readonly id: string;
		readonly describedBy: string | undefined;
		readonly invalid: boolean;
	};

	/**
	 * For a form control: the attributes that tie it to the `Field` around it, if any. Call it
	 * during component setup, and read the result in markup so it stays current.
	 */
	export function fieldAttributes(
		own: () => { id?: string | null; describedBy?: string | null }
	) {
		const field = getContext<FieldContext | undefined>(CONTEXT);
		return {
			get id() {
				return own().id ?? field?.id;
			},
			get 'aria-describedby'() {
				const ids = [own().describedBy, field?.describedBy].filter(Boolean);
				return ids.length > 0 ? ids.join(' ') : undefined;
			},
			get 'aria-invalid'() {
				return field?.invalid ? ('true' as const) : undefined;
			}
		};
	}
</script>

<script lang="ts">
	import { setContext, type Snippet } from 'svelte';

	type Props = {
		label: string;
		hint?: string;
		/** Every message for this field, in server order. */
		errors?: readonly string[];
		/** The control: `TextInput`, `PasswordInput`, `NumberInput` or `Select`. */
		children: Snippet;
	};

	let { label, hint, errors = [], children }: Props = $props();

	const uid = $props.id();
	const controlId = `${uid}-control`;
	const hintId = `${uid}-hint`;
	const errorsId = `${uid}-errors`;

	setContext<FieldContext>(CONTEXT, {
		id: controlId,
		get describedBy() {
			const ids = [hint && hintId, errors.length > 0 && errorsId].filter(Boolean);
			return ids.length > 0 ? ids.join(' ') : undefined;
		},
		get invalid() {
			return errors.length > 0;
		}
	});
</script>

<div class="flex flex-col gap-1">
	<label for={controlId} class="font-medium">{label}</label>
	{@render children()}
	{#if hint}<p id={hintId} class="text-sm text-ink-muted">{hint}</p>{/if}
	{#if errors.length > 0}
		<ul id={errorsId} class="text-sm text-danger">
			{#each errors as message, index (index)}<li>{message}</li>{/each}
		</ul>
	{/if}
</div>
