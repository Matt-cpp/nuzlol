<!-- Saisie des kills d'une partie : champion ennemi → nombre de kills. -->
<script lang="ts">
	import ChampionSelect from '#lib/components/ChampionSelect.svelte';

	let { kills = $bindable() }: { kills: Record<string, number> } = $props();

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
	{#each rows as row, i (i)}
		<div class="row">
			<ChampionSelect bind:value={row.champion} label="Champion tué" />
			<input type="number" min="1" max="30" bind:value={row.count} aria-label="Nombre de kills" />
			<button type="button" class="btn small ghost" onclick={() => rows.splice(i, 1)} aria-label="Retirer">✕</button>
		</div>
	{/each}
	<button type="button" class="btn small" onclick={() => rows.push({ champion: 0, count: 1 })}>+ Ajouter un champion tué</button>
</div>

<style>
	.kills {
		display: grid;
		gap: 0.5rem;
		justify-items: start;
	}

	input[type='number'] {
		width: 5rem;
		padding: 0.5em;
		border-radius: var(--radius-small);
		border: 1px solid var(--line-strong);
		background: var(--bg-sunken);
		color: inherit;
		font: inherit;
	}
</style>
