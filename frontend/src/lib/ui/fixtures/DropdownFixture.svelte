<script lang="ts">
	import Dropdown from '../Dropdown.svelte';

	type Props = { onsignout?: () => void };

	let { onsignout }: Props = $props();
</script>

<button>Before</button>

<!-- On the right of the page, like the account menu: the panel opens leftwards -->
<div class="flex justify-end">
	<Dropdown label="alice, account menu">
		{#snippet trigger()}alice{/snippet}
		{#snippet panel(close)}
			<p>Signed in as alice</p>
			<a href="#stats">Stats</a>
			<button
				onclick={() => {
					close();
					onsignout?.();
				}}>Sign out</button
			>
		{/snippet}
	</Dropdown>
</div>

<button>After</button>
<p>Outside</p>
