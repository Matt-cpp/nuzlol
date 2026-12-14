<!-- Pagination toujours visible ; les boutons désactivés gardent leur libellé. -->
<script lang="ts">
	import Icon from '#lib/components/Icon.svelte';

	let { page = $bindable(), total, size }: { page: number; total: number; size: number } = $props();

	const pages = $derived(Math.max(1, Math.ceil(total / size)));
	const first = $derived(total === 0 ? 0 : (page - 1) * size + 1);
	const last = $derived(Math.min(total, page * size));
</script>

<nav class="pagination" aria-label="Pagination">
	<span class="range">{first}–{last} sur {total}</span>
	<div class="controls">
		<button type="button" class="btn small" disabled={page <= 1} onclick={() => (page -= 1)}>
			<Icon name="chevronLeft" />Précédent
		</button>
		<span class="current" aria-current="page">Page {page} sur {pages}</span>
		<button type="button" class="btn small" disabled={page >= pages} onclick={() => (page += 1)}>
			Suivant<Icon name="chevronRight" />
		</button>
	</div>
</nav>

<style>
	.pagination {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-3);
		padding: var(--space-3) var(--space-4);
		border-top: 1px solid var(--border-1);
		font-size: var(--text-secondary);
		color: var(--fg-2);
	}

	.controls {
		display: flex;
		align-items: center;
		gap: var(--space-2);
	}

	.current {
		padding: 0 var(--space-2);
	}

	@media (max-width: 767.98px) {
		.current {
			display: none;
		}
	}

	.pagination .btn:disabled {
		opacity: 1;
		color: var(--fg-3);
		background: transparent;
	}
</style>
