<!-- Pattern 1 — Liste / Index : les runs du joueur. La création s'ouvre dans un panneau latéral. -->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { api } from '#lib/api.ts';
	import Dialog from '#lib/components/Dialog.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import { confirmation, drafts, session, toasts } from '#lib/state.svelte.ts';
	import type { RulesetRecord, RunKind, RunSummary } from '#lib/types.ts';

	const PAGE_SIZE = 20;
	const LAST_RULESET = 'nuzlol:last-ruleset';
	const STATUS = { lobby: 'En préparation', active: 'En cours', finished: 'Terminée' } as const;
	const FILTERS = { all: 'Tous', open: 'En cours ou en préparation', finished: 'Terminées' } as const;

	let rulesets = $state<RulesetRecord[]>([]);
	let search = $state('');
	let filter = $state<keyof typeof FILTERS>('all');
	let sort = $state<{ key: 'name' | 'created_at'; dir: 1 | -1 }>({ key: 'created_at', dir: -1 });
	let pageNumber = $state(1);
	let searchInput: HTMLInputElement;

	// Création (panneau latéral) : brouillon conservé, dernier ruleset utilisé pré-sélectionné.
	type Draft = { name: string; kind: RunKind; rulesetId: string };
	let creating = $state(false);
	let saving = $state(false);
	let submitted = $state(false);
	let draft = $state<Draft>({ name: '', kind: 'solo', rulesetId: '' });

	$effect(() => {
		if (session.loaded && !session.me) goto('/', { replaceState: true });
		else if (session.me) api.get<RulesetRecord[]>('/rulesets').then((r) => (rulesets = r));
	});

	$effect(() => {
		if (creating) drafts.save('create-run', draft);
	});

	const runs = $derived(session.me?.runs ?? []);
	const visible = $derived(
		runs
			.filter((r) => (filter === 'all' ? true : filter === 'finished' ? r.status === 'finished' : r.status !== 'finished'))
			.filter((r) => r.name.toLowerCase().includes(search.trim().toLowerCase()))
			.sort((a, b) => sort.dir * (sort.key === 'name' ? a.name.localeCompare(b.name, 'fr') : a.created_at.localeCompare(b.created_at)))
	);
	const paged = $derived(visible.slice((pageNumber - 1) * PAGE_SIZE, pageNumber * PAGE_SIZE));
	const filtered = $derived(filter !== 'all' || search.trim() !== '');

	$effect(() => {
		// Revenir à la première page quand la recherche ou le filtre change.
		void search;
		void filter;
		pageNumber = 1;
	});

	function toggleSort(key: 'name' | 'created_at') {
		sort = sort.key === key ? { key, dir: sort.dir === 1 ? -1 : 1 } : { key, dir: key === 'name' ? 1 : -1 };
	}

	const ariaSort = (key: string) => (sort.key === key ? (sort.dir === 1 ? 'ascending' : 'descending') : undefined);

	function clearFilters() {
		search = '';
		filter = 'all';
	}

	function openCreate() {
		const saved = drafts.load<Draft>('create-run');
		draft = saved ?? { name: '', kind: 'solo', rulesetId: localStorage.getItem(LAST_RULESET) ?? '' };
		submitted = false;
		creating = true;
	}

	async function create(event: SubmitEvent) {
		event.preventDefault();
		const form = event.currentTarget as HTMLFormElement;
		submitted = true;
		if (!form.checkValidity()) {
			form.querySelector<HTMLElement>(':invalid')?.focus();
			return;
		}
		saving = true;
		try {
			const run = await api.post<RunSummary>('/runs', { name: draft.name, kind: draft.kind, ruleset_id: draft.rulesetId || null });
			localStorage.setItem(LAST_RULESET, draft.rulesetId);
			drafts.clear('create-run');
			await session.refresh();
			creating = false;
			goto(`/runs/${run.id}`);
		} catch (error) {
			toasts.error(error);
		} finally {
			saving = false;
		}
	}

	async function activate(run: RunSummary) {
		try {
			await api.put('/me/active-run', { run_id: run.id });
			await session.refresh();
			toasts.push(`Tes parties comptent maintenant pour « ${run.name} »`, 'success');
		} catch (error) {
			toasts.error(error);
		}
	}

	async function remove(run: RunSummary) {
		const others = run.member_count > 1 ? ` Les ${run.member_count - 1} autres joueurs la perdront aussi.` : '';
		const ok = await confirmation.ask({
			title: `Supprimer la run « ${run.name} » ?`,
			body: `Son roster, ses parties et tout son historique seront effacés définitivement.${others}`,
			confirmLabel: 'Supprimer la run'
		});
		if (!ok) return;
		try {
			await api.delete(`/runs/${run.id}`);
			await session.refresh();
			toasts.push(`« ${run.name} » a été supprimée`, 'success');
		} catch (error) {
			toasts.error(error);
		}
	}

	function onkeydown(event: KeyboardEvent) {
		const target = event.target as HTMLElement;
		if (event.key === '/' && !creating && !target.closest('input, textarea, select, [contenteditable]')) {
			event.preventDefault();
			searchInput.focus();
		}
	}

	const date = (iso: string) => new Date(iso).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' });
</script>

<svelte:window {onkeydown} />

<div class="page">
	<header class="page-head">
		<div class="titles">
			<h1>Mes runs</h1>
			<p class="lede">Les runs auxquelles tu participes. Tes parties comptent pour la run active.</p>
		</div>
		<div class="actions">
			<button class="btn primary" onclick={openCreate}><Icon name="plus" />Créer une run</button>
		</div>
	</header>

	{#if session.me && session.me.riot_accounts.length === 0}
		<p class="callout warning">
			Aucun compte Riot n'est lié : tes parties ne peuvent pas être suivies.
			<a href="/profile">Lier un compte Riot</a>
		</p>
	{/if}

	<div class="list-toolbar">
		<div class="field search-field">
			<label for="runs-search">Rechercher <kbd>/</kbd></label>
			<div class="search">
				<Icon name="search" />
				<input id="runs-search" type="search" bind:value={search} bind:this={searchInput} placeholder="Nom de la run" />
			</div>
		</div>
		<div class="field">
			<label for="runs-filter">Statut</label>
			<select id="runs-filter" bind:value={filter}>
				{#each Object.entries(FILTERS) as [value, label] (value)}
					<option {value}>{label}</option>
				{/each}
			</select>
		</div>
	</div>

	{#if filtered}
		<div class="chips">
			{#if search.trim()}
				<span class="chip">Nom : « {search.trim()} »<button aria-label="Retirer la recherche" onclick={() => (search = '')}><Icon name="close" size={14} /></button></span>
			{/if}
			{#if filter !== 'all'}
				<span class="chip">Statut : {FILTERS[filter]}<button aria-label="Retirer le filtre de statut" onclick={() => (filter = 'all')}><Icon name="close" size={14} /></button></span>
			{/if}
			<button class="btn ghost small" onclick={clearFilters}>Effacer les filtres</button>
		</div>
	{/if}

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
							<th scope="col">Type</th>
							<th scope="col">Statut</th>
							<th scope="col">Rôle</th>
							<th scope="col" aria-sort={ariaSort('created_at')}>
								<button class="sort" onclick={() => toggleSort('created_at')}>
									Créée le{#if sort.key === 'created_at'}<Icon name={sort.dir === 1 ? 'arrowUp' : 'arrowDown'} size={12} />{/if}
								</button>
							</th>
							<th scope="col"><span class="sr-only">Actions</span></th>
						</tr>
					</thead>
					<tbody>
						{#each paged as run (run.id)}
							<tr>
								<td>
									<a class="row-link" href="/runs/{run.id}">{run.name}<Icon name="chevronRight" size={14} /></a>
									{#if run.is_active}<span class="status accent active-mark">Run active</span>{/if}
								</td>
								<td class="muted">{run.kind === 'solo' ? 'Solo' : `Équipe · ${run.member_count}`}</td>
								<td><span class="status" class:success={run.status === 'active'} class:hollow={run.status === 'lobby'}>{STATUS[run.status]}</span></td>
								<td class="muted">{run.role === 'owner' ? 'Owner' : 'Membre'}</td>
								<td class="muted nowrap">{date(run.created_at)}</td>
								<td>
									<div class="row-actions">
										{#if run.status !== 'finished' && !run.is_active}
											<button class="btn small" onclick={() => activate(run)}>Jouer pour cette run</button>
										{/if}
										{#if run.role === 'owner'}
											<button class="btn small danger-ghost" onclick={() => remove(run)} aria-label="Supprimer la run « {run.name} »">Supprimer</button>
										{/if}
									</div>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{:else if filtered}
			<div class="empty">
				<h3>Aucune run ne correspond</h3>
				<p>Aucune run ne correspond à ta recherche ou au statut choisi. Élargis les critères pour retrouver tes runs.</p>
				<button class="btn" onclick={clearFilters}>Effacer les filtres</button>
			</div>
		{:else}
			<div class="empty">
				<h3>Aucune run pour l'instant</h3>
				<p>Une run suit ton roster partie après partie. Crée-en une, ou rejoins celle d'un ami grâce à son lien d'invitation.</p>
				<button class="btn primary" onclick={openCreate}><Icon name="plus" />Créer une run</button>
			</div>
		{/if}
		<Pagination bind:page={pageNumber} total={visible.length} size={PAGE_SIZE} />
	</div>
</div>

<Dialog open={creating} variant="drawer" title="Créer une run" closeButton onclose={() => (creating = false)}>
	{#snippet children()}
		<form id="create-run" class="stack create" class:submitted onsubmit={create} novalidate>
			<div class="field">
				<label for="run-name">Nom</label>
				<!-- svelte-ignore a11y_autofocus -->
				<input id="run-name" type="text" bind:value={draft.name} required maxlength="80" autocomplete="off" autofocus />
				<p class="error">Donne un nom à la run pour la retrouver dans ta liste.</p>
			</div>
			<fieldset>
				<legend>Type</legend>
				<label class="choice">
					<input type="radio" bind:group={draft.kind} value="solo" />
					<span>Solo<span class="hint">Un seul roster, le tien.</span></span>
				</label>
				<label class="choice">
					<input type="radio" bind:group={draft.kind} value="team" />
					<span>Équipe<span class="hint">Chacun son roster, suivis ensemble en direct.</span></span>
				</label>
			</fieldset>
			<div class="field">
				<label for="run-rules">Règles</label>
				<select id="run-rules" bind:value={draft.rulesetId}>
					<option value="">Nuzlocke classique (par défaut)</option>
					{#each rulesets as ruleset (ruleset.id)}
						<option value={ruleset.id}>{ruleset.name}</option>
					{/each}
				</select>
				<p class="hint">Les règles sont figées à la création de la run. <a href="/rulesets">Gérer mes règles</a></p>
			</div>
		</form>
	{/snippet}
	{#snippet footer()}
		<button type="button" class="btn" onclick={() => (creating = false)}>Annuler</button>
		<button type="submit" form="create-run" class="btn primary" aria-busy={saving} disabled={saving}>Créer la run</button>
	{/snippet}
</Dialog>

<style>
	.active-mark {
		margin-left: var(--space-3);
		font-size: var(--text-meta);
	}

	.row-actions {
		display: flex;
		justify-content: flex-end;
		gap: var(--space-2);
	}

	.nowrap {
		white-space: nowrap;
	}

	.create .hint {
		font-size: var(--text-meta);
		color: var(--fg-3);
	}

	@media (max-width: 767.98px) {
		.list-toolbar > .field {
			flex: 1 1 100%;
			max-width: none;
		}
	}
</style>
