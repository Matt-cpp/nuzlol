<!-- Pattern 1 — Liste / Index : les rulesets personnalisés du joueur. -->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { api } from '#lib/api.ts';
	import Icon from '#lib/components/Icon.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import { confirmation, session, toasts } from '#lib/state.svelte.ts';
	import type { RulesetConfig, RulesetRecord } from '#lib/types.ts';

	const PAGE_SIZE = 20;
	let rulesets = $state<RulesetRecord[]>([]);
	let loaded = $state(false);
	let creating = $state(false);
	let search = $state('');
	let sort = $state<{ key: 'name' | 'updated_at'; dir: 1 | -1 }>({ key: 'updated_at', dir: -1 });
	let pageNumber = $state(1);
	let searchInput: HTMLInputElement;

	$effect(() => {
		if (session.loaded && !session.me) goto('/', { replaceState: true });
		else if (session.me) load();
	});

	async function load() {
		try {
			rulesets = await api.get<RulesetRecord[]>('/rulesets');
		} catch (error) {
			toasts.error(error);
		} finally {
			loaded = true;
		}
	}

	const visible = $derived(
		rulesets
			.filter((r) => r.name.toLowerCase().includes(search.trim().toLowerCase()))
			.sort((a, b) => sort.dir * (sort.key === 'name' ? a.name.localeCompare(b.name, 'fr') : a.updated_at.localeCompare(b.updated_at)))
	);
	const paged = $derived(visible.slice((pageNumber - 1) * PAGE_SIZE, pageNumber * PAGE_SIZE));

	$effect(() => {
		void search;
		pageNumber = 1;
	});

	function toggleSort(key: 'name' | 'updated_at') {
		sort = sort.key === key ? { key, dir: sort.dir === 1 ? -1 : 1 } : { key, dir: key === 'name' ? 1 : -1 };
	}

	const ariaSort = (key: string) => (sort.key === key ? (sort.dir === 1 ? 'ascending' : 'descending') : undefined);

	async function create(from: RulesetConfig, name: string, parent: string | null = null) {
		try {
			const created = await api.post<RulesetRecord>('/rulesets', { name, config: from, parent_id: parent });
			goto(`/rulesets/${created.id}`);
		} catch (error) {
			toasts.error(error);
		}
	}

	async function fromDefault() {
		creating = true;
		try {
			const config = await api.get<RulesetConfig>('/rulesets/default');
			await create(config, 'Mes règles');
		} catch (error) {
			toasts.error(error);
		} finally {
			creating = false;
		}
	}

	async function remove(ruleset: RulesetRecord) {
		const ok = await confirmation.ask({
			title: `Supprimer le ruleset « ${ruleset.name} » ?`,
			body: 'Il disparaît de ta liste. Les runs déjà créées avec lui gardent leurs règles.',
			confirmLabel: 'Supprimer le ruleset'
		});
		if (!ok) return;
		try {
			await api.delete(`/rulesets/${ruleset.id}`);
			toasts.push(`« ${ruleset.name} » a été supprimé`, 'success');
			await load();
		} catch (error) {
			toasts.error(error);
		}
	}

	function onkeydown(event: KeyboardEvent) {
		const target = event.target as HTMLElement;
		if (event.key === '/' && !target.closest('input, textarea, select, [contenteditable], dialog')) {
			event.preventDefault();
			searchInput.focus();
		}
	}

	const summary = (c: RulesetConfig) => {
		const g = c.game_type as { capture_every?: number } | undefined;
		const d = c.drops as { chance_per_kill?: number; enabled?: boolean } | undefined;
		const s = c.starter as { pool_size?: number } | undefined;
		return `${s?.pool_size ?? '?'} starters · capture toutes les ${g?.capture_every ?? '?'} parties · drop ${d?.enabled ? `${Math.round((d.chance_per_kill ?? 0) * 100)} %` : 'désactivé'}`;
	};

	const date = (iso: string) => new Date(iso).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' });
</script>

<svelte:window {onkeydown} />

<div class="page">
	<header class="page-head">
		<div class="titles">
			<h1>Mes règles</h1>
			<p class="lede">
				Un ruleset est copié et figé dans la run au moment de sa création : le modifier ensuite ne
				change pas les runs en cours.
			</p>
		</div>
		<div class="actions">
			<button class="btn primary" onclick={fromDefault} disabled={creating} aria-busy={creating}>
				{#if !creating}<Icon name="plus" />{/if}Créer un ruleset
			</button>
		</div>
	</header>

	<p class="callout">
		<span><strong>Nuzlocke classique</strong> est utilisé par défaut. Comme dans un Nuzlocke classique, perdre une partie fait perdre ses captures (drops et roue).</span>
	</p>

	<div class="list-toolbar">
		<div class="field search-field">
			<label for="rulesets-search">Rechercher <kbd>/</kbd></label>
			<div class="search">
				<Icon name="search" />
				<input id="rulesets-search" type="search" bind:value={search} bind:this={searchInput} placeholder="Nom du ruleset" />
			</div>
		</div>
	</div>

	<div class="table-frame">
		{#if paged.length}
			<div class="table-scroll">
				<table class="data">
					<thead>
						<tr>
							<th scope="col" aria-sort={ariaSort('name')}>
								<button class="sort" onclick={() => toggleSort('name')}>
									Nom{#if sort.key === 'name'}<Icon name={sort.dir === 1 ? 'arrowUp' : 'arrowDown'} size={12} />{/if}
								</button>
							</th>
							<th scope="col">Résumé</th>
							<th scope="col" aria-sort={ariaSort('updated_at')}>
								<button class="sort" onclick={() => toggleSort('updated_at')}>
									Modifié le{#if sort.key === 'updated_at'}<Icon name={sort.dir === 1 ? 'arrowUp' : 'arrowDown'} size={12} />{/if}
								</button>
							</th>
							<th scope="col"><span class="sr-only">Actions</span></th>
						</tr>
					</thead>
					<tbody>
						{#each paged as ruleset (ruleset.id)}
							<tr>
								<td><a class="row-link" href="/rulesets/{ruleset.id}">{ruleset.name}<Icon name="chevronRight" size={14} /></a></td>
								<td class="muted">{summary(ruleset.config)}</td>
								<td class="muted nowrap">{date(ruleset.updated_at)}</td>
								<td>
									<div class="row-actions">
										<button class="btn small" onclick={() => create(ruleset.config, `${ruleset.name} (copie)`, ruleset.id)} aria-label="Dupliquer « {ruleset.name} »">Dupliquer</button>
										<button class="btn small danger-ghost" onclick={() => remove(ruleset)} aria-label="Supprimer « {ruleset.name} »">Supprimer</button>
									</div>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{:else if loaded && search.trim()}
			<div class="empty">
				<h3>Aucun ruleset ne correspond</h3>
				<p>Aucun nom ne contient « {search.trim()} ».</p>
				<button class="btn" onclick={() => (search = '')}>Effacer la recherche</button>
			</div>
		{:else if loaded}
			<div class="empty">
				<h3>Aucun ruleset personnalisé</h3>
				<p>Pars des règles classiques et ajuste starters, captures, drops ou pénalités pour tes prochaines runs.</p>
				<button class="btn primary" onclick={fromDefault} disabled={creating}><Icon name="plus" />Créer un ruleset</button>
			</div>
		{:else}
			<div class="loading" aria-busy="true" aria-label="Chargement"></div>
		{/if}
		<Pagination bind:page={pageNumber} total={visible.length} size={PAGE_SIZE} />
	</div>
</div>

<style>
	.row-actions {
		display: flex;
		justify-content: flex-end;
		gap: var(--space-2);
	}

	.nowrap {
		white-space: nowrap;
	}

	.loading {
		height: 120px;
	}
</style>
