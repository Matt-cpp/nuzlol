<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, errorMessage } from '#lib/api.ts';
	import { session, toasts } from '#lib/state.svelte.ts';
	import type { RulesetConfig, RulesetRecord } from '#lib/types.ts';

	let rulesets = $state<RulesetRecord[]>([]);
	let loaded = $state(false);

	$effect(() => {
		if (session.loaded && !session.me) goto('/', { replaceState: true });
		else if (session.me) load();
	});

	async function load() {
		rulesets = await api.get<RulesetRecord[]>('/rulesets');
		loaded = true;
	}

	async function create(from: RulesetConfig, name: string, parent: string | null = null) {
		try {
			const created = await api.post<RulesetRecord>('/rulesets', { name, config: from, parent_id: parent });
			goto(`/rulesets/${created.id}`);
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	async function fromDefault() {
		const config = await api.get<RulesetConfig>('/rulesets/default');
		await create(config, 'Mes règles');
	}

	async function remove(ruleset: RulesetRecord) {
		if (!confirm(`Supprimer « ${ruleset.name} » ? Les runs déjà créées ne changent pas.`)) return;
		await api.delete(`/rulesets/${ruleset.id}`);
		await load();
	}

	const summary = (c: RulesetConfig) => {
		const g = c.game_type as { capture_every?: number } | undefined;
		const d = c.drops as { chance_per_kill?: number; enabled?: boolean } | undefined;
		const s = c.starter as { pool_size?: number } | undefined;
		return `${s?.pool_size ?? '?'} starters · capture toutes les ${g?.capture_every ?? '?'} parties · drop ${d?.enabled ? `${Math.round((d.chance_per_kill ?? 0) * 100)} %` : 'désactivé'}`;
	};
</script>

<div class="row head">
	<h1>Mes règles</h1>
	<button class="btn primary" onclick={fromDefault}>Nouveau ruleset</button>
</div>
<p class="muted">
	Un ruleset est copié et figé dans la run au moment de sa création : le modifier ensuite ne change
	pas les runs en cours.
</p>

<div class="list">
	<article class="card">
		<h3>Nuzlocke classique <span class="badge gold">Par défaut</span></h3>
		<p class="faint">
			Les règles du serveur, utilisées si tu n'en choisis pas d'autres. Comme dans un Nuzlocke
			classique, perdre une partie fait perdre ses captures (drops et roue).
		</p>
	</article>
	{#each rulesets as ruleset (ruleset.id)}
		<article class="card row item">
			<div>
				<h3><a href="/rulesets/{ruleset.id}">{ruleset.name}</a></h3>
				<p class="faint">{summary(ruleset.config)}</p>
			</div>
			<div class="row">
				<a class="btn small" href="/rulesets/{ruleset.id}">Modifier</a>
				<button class="btn small" onclick={() => create(ruleset.config, `${ruleset.name} (copie)`, ruleset.id)}>Dupliquer</button>
				<button class="btn small danger" onclick={() => remove(ruleset)}>Supprimer</button>
			</div>
		</article>
	{:else}
		{#if loaded}<p class="muted">Tu n'as pas encore de ruleset personnalisé.</p>{/if}
	{/each}
</div>

<style>
	.head {
		justify-content: space-between;
	}

	.head h1 {
		margin: 0;
	}

	.list {
		display: grid;
		gap: 0.8rem;
		margin-top: 1rem;
	}

	.item {
		justify-content: space-between;
	}

	h3 {
		margin: 0 0 0.2rem;
	}

	p {
		margin: 0;
	}
</style>
