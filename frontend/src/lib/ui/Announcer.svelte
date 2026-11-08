<script lang="ts">
	import { announcements } from './announce.svelte.ts';
</script>

<!-- The app renders this once. Each region must exist before its first message arrives -->
<div class="sr-only">
	<div role="status" aria-live="polite" aria-atomic="false" aria-relevant="additions">
		{#each announcements.polite as { id, text } (id)}<p>{text}</p>{/each}
	</div>
	<div role="alert" aria-live="assertive" aria-atomic="false" aria-relevant="additions">
		{#each announcements.assertive as { id, text } (id)}<p>{text}</p>{/each}
	</div>
</div>
