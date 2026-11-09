<script lang="ts">
	// Focusing the main landmark directly keeps `#content` out of the URL and the history
	function skip(event: MouseEvent) {
		const content = document.getElementById('content');
		if (!content) return;
		event.preventDefault();
		content.focus();
	}
</script>

<!-- The first focusable element on every page in the shell -->
<a
	href="#content"
	onclick={skip}
	class="sr-only rounded-lg bg-surface px-4 py-3 font-semibold text-ink shadow-sm focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50"
>
	Skip to content
</a>
