<!-- Saisie des kills d'une partie : champion ennemi → nombre de kills. -->
<script lang="ts">
	import ChampionSelect from '#lib/components/ChampionSelect.svelte';
	import Icon from '#lib/components/Icon.svelte';

	let { kills = $bindable() }: { kills: Record<string, number> } = $props();

	const id = $props.id();
	let rows = $state(Object.entries(kills).map(([champion, count]) => ({ champion: Number(champion), count })));

	$effect(() => {
		const next: Record<string, number> = {};
		for (const row of rows) {
			if (row.champion > 0 && row.count > 0) next[String(row.champion)] = (next[String(row.champion)] ?? 0) + row.count;
		}
		kills = next;
	});
</script>

<div class="kills">
	{#if rows.length}
		<div class="grid">
			<span class="head" id="{id}-champion">Champion tué</span>
			<span class="head" id="{id}-count">Kills</span>
			<span></span>
			{#each rows as row, i (i)}
				<ChampionSelect bind:value={row.champion} labelledby="{id}-champion" />
				<input type="number" min="1" max="30" bind:value={row.count} aria-labelledby="{id}-count" />
				<button type="button" class="icon-btn" onclick={() => rows.splice(i, 1)} aria-label="Retirer ce champion" data-tooltip="Retirer ce champion">
					<Icon name="close" />
				</button>
			{/each}
		</div>
	{:else}
		<p class="meta">Aucun kill saisi.</p>
	{/if}
	<button type="button" class="btn small" onclick={() => rows.push({ champion: 0, count: 1 })}>
		<Icon name="plus" />Ajouter un champion tué
	</button>
</div>

<style>
	.kills {
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: var(--space-2);
	}

	.grid {
		display: grid;
		grid-template-columns: minmax(0, 1fr) 80px auto;
		align-items: center;
		gap: var(--space-2);
		width: 100%;
	}

	.head {
		font-size: var(--text-meta);
		line-height: var(--leading-meta);
		color: var(--fg-2);
	}

	input[type='number'] {
		width: 100%;
	}
</style>
