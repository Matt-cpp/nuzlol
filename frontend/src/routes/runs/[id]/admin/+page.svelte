<!-- Pattern 8 — Panneau partagé : les parties enregistrées à gauche, leur correction (ou une saisie manuelle) à droite. -->
<script lang="ts">
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { api } from '#lib/api.ts';
	import ChampionIcon from '#lib/components/ChampionIcon.svelte';
	import ChampionSelect from '#lib/components/ChampionSelect.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import KillsEditor from '#lib/components/KillsEditor.svelte';
	import { QUEUES, queueName } from '#lib/feed.ts';
	import { champions, drafts, toasts } from '#lib/state.svelte.ts';
	import type { CorrectionPreview, RunEvent, RunView } from '#lib/types.ts';

	const runId = $derived(page.params.id ?? '');
	let run = $state<RunView | null>(null);
	let events = $state<RunEvent[]>([]);

	// Panneau de droite : rien, la correction d'une partie, ou la saisie d'une partie manquante.
	let mode = $state<'none' | 'edit' | 'manual'>('none');
	let detail: HTMLElement | undefined = $state();

	// Saisie manuelle (brouillon conservé dans le navigateur)
	type Manual = { member_id: string; champion: number; queue_id: number; win: boolean; remake: boolean; kills: Record<string, number>; reason: string };
	const blank = (): Manual => ({ member_id: '', champion: 0, queue_id: 420, win: true, remake: false, kills: {}, reason: '' });
	let formKey = $state(0);
	let manual = $state<Manual>(blank());
	let manualSubmitted = $state(false);
	let championTouched = $state(false);
	let saving = $state(false);
	const draftKey = $derived(`manual-game:${runId}`);

	$effect(() => {
		const saved = drafts.load<Manual>(draftKey);
		if (saved) {
			manual = saved;
			formKey += 1;
		}
	});

	$effect(() => {
		if (mode === 'manual') drafts.save(draftKey, manual);
	});

	const championInvalid = $derived((championTouched || manualSubmitted) && !manual.champion);

	// Correction en cours
	let editing = $state<RunEvent | null>(null);
	let draft = $state<Record<string, unknown> | null>(null);
	let voiding = $state(false);
	let preview = $state<CorrectionPreview | null>(null);
	let reason = $state('');
	let reasonSubmitted = $state(false);

	const names = $derived(Object.fromEntries((run?.members ?? []).map((m) => [m.user_id, m.display_name])));
	const gameEvents = $derived(events.filter((e) => e.type === 'game_finished').reverse());

	async function load() {
		try {
			const [view, journal] = await Promise.all([
				api.get<RunView>(`/runs/${runId}`),
				api.get<RunEvent[]>(`/runs/${runId}/events`)
			]);
			if (view.my_role !== 'owner') {
				goto(`/runs/${runId}`);
				return;
			}
			run = view;
			events = journal;
			if (!manual.member_id) manual.member_id = view.members[0]?.user_id ?? '';
		} catch (error) {
			toasts.error(error);
			goto('/runs');
		}
	}

	$effect(() => {
		if (runId) load();
	});

	async function submitManual(event: SubmitEvent) {
		event.preventDefault();
		const form = event.currentTarget as HTMLFormElement;
		manualSubmitted = true;
		if (!manual.champion || !form.checkValidity()) {
			form.querySelector<HTMLElement>('[aria-invalid="true"], :invalid')?.focus();
			return;
		}
		saving = true;
		try {
			await api.post(`/runs/${runId}/manual-games`, manual);
			toasts.push('Partie enregistrée', 'success');
			manual = { ...manual, champion: 0, kills: {}, reason: '' };
			manualSubmitted = false;
			championTouched = false;
			drafts.clear(draftKey);
			formKey += 1;
			await load();
		} catch (error) {
			toasts.error(error);
		} finally {
			saving = false;
		}
	}

	function openManual() {
		editing = null;
		mode = 'manual';
		focusDetail();
	}

	function closeDetail() {
		const seq = editing?.seq;
		editing = null;
		mode = 'none';
		if (seq !== undefined) requestAnimationFrame(() => document.getElementById(`event-${seq}`)?.focus());
	}

	function focusDetail() {
		requestAnimationFrame(() => detail?.focus());
	}

	// Flèches haut/bas : parcourir la liste ; Entrée : passer au panneau de droite.
	function onListKey(event: KeyboardEvent, index: number) {
		const delta = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0;
		if (delta) {
			event.preventDefault();
			const next = gameEvents[index + delta];
			if (next) {
				startEdit(next);
				document.getElementById(`event-${next.seq}`)?.focus();
			}
		} else if (event.key === 'Enter') {
			event.preventDefault();
			const current = gameEvents[index];
			if (current) startEdit(current);
			focusDetail();
		}
	}

	function startEdit(event: RunEvent) {
		mode = 'edit';
		reasonSubmitted = false;
		editing = event;
		draft = event.payload ? structuredClone($state.snapshot(event.payload)) : null;
		voiding = event.payload === null;
		preview = null;
		reason = '';
	}

	const payload = () => (voiding ? null : draft);

	async function showPreview() {
		if (!editing) return;
		try {
			preview = await api.post<CorrectionPreview>(`/runs/${runId}/corrections/preview`, {
				target_seq: editing.seq,
				payload: payload()
			});
		} catch (error) {
			toasts.error(error);
		}
	}

	async function apply() {
		if (!editing) return;
		reasonSubmitted = true;
		if (!reason.trim()) {
			document.getElementById('correction-reason')?.focus();
			return;
		}
		try {
			await api.post(`/runs/${runId}/corrections`, { target_seq: editing.seq, payload: payload(), reason });
			toasts.push('Correction appliquée', 'success');
			editing = null;
			mode = 'none';
			preview = null;
			await load();
		} catch (error) {
			toasts.error(error);
		}
	}

	const date = (iso: string) => new Date(iso).toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
	const killTotal = (p: Record<string, unknown> | null) =>
		p ? Object.values((p.kills as Record<string, number>) ?? {}).reduce((a, b) => a + b, 0) : 0;
	const outcome = (p: Record<string, unknown>) => (p.remake ? 'Remake' : p.win ? 'Victoire' : 'Défaite');
	const diffNames = (keys: number[]) => keys.map((k) => champions.name(k)).join(', ') || '—';
</script>

<div class="page">
	<header class="page-head">
		<div class="titles">
			<nav class="crumbs" aria-label="Fil d'Ariane">
				<a href="/runs">Mes runs</a><Icon name="chevronRight" size={12} />
				<a href="/runs/{runId}">{run?.name ?? 'Run'}</a><Icon name="chevronRight" size={12} />
				<span aria-current="page">Corrections</span>
			</nav>
			<h1>Corrections</h1>
			<p class="lede">Chaque saisie et chaque correction est enregistrée avec sa raison, visible dans le journal. Le journal d'origine n'est jamais effacé.</p>
		</div>
		<div class="actions">
			<button class="btn primary" onclick={openManual}><Icon name="plus" />Saisir une partie</button>
		</div>
	</header>

	{#if run}
		<div class="split" class:showing-detail={mode !== 'none'}>
			<section class="list" aria-labelledby="games-title">
				<h2 id="games-title" class="pane-title">Parties enregistrées <span class="count">{gameEvents.length}</span></h2>
				{#if gameEvents.length}
					<ul class="events">
						{#each gameEvents as event, index (event.seq)}
							{@const p = event.payload}
							<li>
								<button
									id="event-{event.seq}"
									class="event"
									aria-current={editing?.seq === event.seq ? 'true' : undefined}
									onclick={() => startEdit(event)}
									onkeydown={(e) => onListKey(e, index)}
								>
									{#if p}
										<ChampionIcon key={Number(p.champion)} size={32} />
										<span class="event-text">
											<span class="event-title">
												{names[String(p.member_id)] ?? 'Joueur'} ·
												<span class:tone-success={p.win && !p.remake} class:tone-danger={!p.win && !p.remake}>{outcome(p)}</span>
											</span>
											<span class="meta">{queueName(Number(p.queue_id))} · {killTotal(p)} kill{killTotal(p) > 1 ? 's' : ''}{p.manual ? ' · saisie manuelle' : ''}{event.corrected ? ' · corrigée' : ''}</span>
										</span>
									{:else}
										<span class="void" aria-hidden="true"></span>
										<span class="event-text">
											<span class="event-title muted">Partie annulée</span>
											<span class="meta">{event.corrected ? 'corrigée' : ''}</span>
										</span>
									{/if}
									<span class="event-meta meta">#{event.seq}<br />{date(event.occurred_at)}</span>
								</button>
							</li>
						{/each}
					</ul>
				{:else}
					<div class="empty">
						<h3>Aucune partie enregistrée</h3>
						<p>Les parties détectées apparaissent ici. Si une partie manque, saisis-la à la main.</p>
						<button class="btn primary" onclick={openManual}><Icon name="plus" />Saisir une partie</button>
					</div>
				{/if}
			</section>

			<section class="detail" bind:this={detail} tabindex="-1" aria-label="Détail">
				{#if mode !== 'none'}
					<button class="btn ghost small back" onclick={closeDetail}><Icon name="chevronLeft" />Toutes les parties</button>
				{/if}

				{#if mode === 'edit' && editing}
					<div class="stack">
						<div class="pane-head">
							<h2 class="pane-title">Corriger la partie #{editing.seq}</h2>
							<button class="icon-btn" aria-label="Fermer la correction" data-tooltip="Fermer" onclick={closeDetail}><Icon name="close" /></button>
						</div>
						{#if editing.corrected && editing.reason}<p class="callout">Déjà corrigée : {editing.reason}</p>{/if}
						<label class="choice">
							<input type="checkbox" bind:checked={voiding} />
							<span>Annuler cette partie<span class="hint">Elle ne comptera plus du tout.</span></span>
						</label>
						{#if !voiding && draft}
							<fieldset>
								<legend>Résultat</legend>
								<div class="row">
									<label class="choice"><input type="radio" bind:group={draft.win} value={true} /> Victoire</label>
									<label class="choice"><input type="radio" bind:group={draft.win} value={false} /> Défaite</label>
									<label class="choice"><input type="checkbox" bind:checked={() => Boolean(draft?.remake), (v) => draft && (draft.remake = v)} /> Remake</label>
								</div>
							</fieldset>
							<div class="field">
								<label for="edit-champion">Champion joué</label>
								<ChampionSelect id="edit-champion" bind:value={() => Number(draft?.champion ?? 0), (v) => draft && (draft.champion = v)} />
							</div>
							<div class="field">
								<span class="label">Champions tués</span>
								{#key editing.seq}
									<KillsEditor bind:kills={() => (draft?.kills as Record<string, number>) ?? {}, (v) => draft && (draft.kills = v)} />
								{/key}
							</div>
						{/if}
						<div class="row">
							<button class="btn" onclick={showPreview}>Voir les conséquences</button>
						</div>

						{#if preview}
							<div class="preview">
								<h3>Conséquences</h3>
								{#if !preview.has_changes}
									<p class="muted">Aucun changement sur les rosters ni sur le statut de la run.</p>
								{/if}
								{#if preview.status_before !== preview.status_after}
									<p>Statut de la run : <strong>{preview.status_before}</strong> → <strong>{preview.status_after}</strong></p>
								{/if}
								{#each preview.members as diff (diff.member_id)}
									<dl>
										<dt>{names[diff.member_id] ?? 'Joueur'}</dt>
										<dd>Vivants : {diffNames(diff.alive_before)} → {diffNames(diff.alive_after)}</dd>
										<dd>Morts : {diffNames(diff.dead_before)} → {diffNames(diff.dead_after)}</dd>
									</dl>
								{/each}
								{#each preview.skipped as skip (skip.seq)}
									<p class="callout warning">L'événement #{skip.seq} ({skip.type}) ne s'appliquera plus : {skip.message}</p>
								{/each}
								<div class="field" class:invalid={reasonSubmitted && !reason.trim()}>
									<label for="correction-reason">Raison</label>
									<input
										id="correction-reason"
										type="text"
										bind:value={reason}
										maxlength="500"
										placeholder="ex. défaite mal détectée"
										aria-invalid={reasonSubmitted && !reason.trim() ? 'true' : undefined}
										aria-describedby="correction-reason-error"
									/>
									<p class="error" id="correction-reason-error">Indique pourquoi tu corriges cette partie : la raison est visible dans le journal.</p>
								</div>
								<div class="row">
									<button class="btn primary" onclick={apply}>Appliquer la correction</button>
								</div>
							</div>
						{/if}
					</div>
				{:else if mode === 'manual'}
					<form class="stack" class:submitted={manualSubmitted} onsubmit={submitManual} novalidate>
						<div class="pane-head">
							<h2 class="pane-title">Saisir une partie manquante</h2>
							<button type="button" class="icon-btn" aria-label="Fermer la saisie" data-tooltip="Fermer" onclick={closeDetail}><Icon name="close" /></button>
						</div>
						<p class="muted secondary">Si le suivi automatique n'a pas pu récupérer une partie, entre-la ici.</p>
						<div class="field">
							<label for="manual-member">Joueur</label>
							<select id="manual-member" bind:value={manual.member_id}>
								{#each run.members as member (member.user_id)}
									<option value={member.user_id}>{member.display_name}</option>
								{/each}
							</select>
						</div>
						<div class="field" class:invalid={championInvalid}>
							<label for="manual-champion">Champion joué</label>
							<ChampionSelect id="manual-champion" bind:value={manual.champion} invalid={championInvalid} onblur={() => (championTouched = true)} />
							<p class="error">Choisis le champion joué pendant cette partie.</p>
						</div>
						<div class="field">
							<label for="manual-queue">File</label>
							<select id="manual-queue" bind:value={manual.queue_id}>
								{#each Object.entries(QUEUES) as [id, label] (id)}
									<option value={Number(id)}>{label}</option>
								{/each}
							</select>
						</div>
						<fieldset>
							<legend>Résultat</legend>
							<div class="row">
								<label class="choice"><input type="radio" bind:group={manual.win} value={true} /> Victoire</label>
								<label class="choice"><input type="radio" bind:group={manual.win} value={false} /> Défaite</label>
								<label class="choice"><input type="checkbox" bind:checked={manual.remake} /> Remake</label>
							</div>
						</fieldset>
						<div class="field">
							<span class="label">Champions tués</span>
							{#key formKey}<KillsEditor bind:kills={manual.kills} />{/key}
						</div>
						<div class="field">
							<label for="manual-reason">Raison</label>
							<input id="manual-reason" type="text" bind:value={manual.reason} required maxlength="500" placeholder="ex. partie non détectée" />
							<p class="error">Indique pourquoi tu saisis cette partie : la raison est visible dans le journal.</p>
						</div>
						<div class="row">
							<button class="btn primary" type="submit" aria-busy={saving} disabled={saving}>Enregistrer la partie</button>
						</div>
					</form>
				{:else}
					<div class="empty">
						<h3>Aucune partie sélectionnée</h3>
						<p>Choisis une partie dans la liste pour corriger son résultat, son champion ou ses kills, ou saisis une partie que le suivi automatique a manquée.</p>
						<button class="btn" onclick={openManual}><Icon name="plus" />Saisir une partie</button>
					</div>
				{/if}
			</section>
		</div>
	{:else}
		<div class="split" aria-busy="true" aria-label="Chargement">
			<div class="skeleton" style="height: 420px"></div>
			<div class="skeleton" style="height: 420px"></div>
		</div>
	{/if}
</div>

<style>
	.split {
		display: grid;
		grid-template-columns: minmax(0, 400px) minmax(0, 1fr);
		gap: var(--space-6);
		align-items: start;
	}

	.list,
	.detail {
		background: var(--surface-1);
		border: 1px solid var(--border-1);
		border-radius: var(--radius);
		box-shadow: var(--edge);
	}

	.list {
		overflow: hidden;
	}

	.detail {
		padding: var(--space-6);
	}

	.detail:focus-visible {
		outline-offset: 2px;
	}

	.pane-title {
		display: flex;
		align-items: baseline;
		gap: var(--space-2);
		font-size: var(--text-body);
	}

	.list > .pane-title {
		padding: var(--space-4);
		border-bottom: 1px solid var(--border-1);
	}

	.count {
		color: var(--fg-3);
		font-weight: var(--weight-regular);
	}

	.pane-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-4);
	}

	.events {
		list-style: none;
		margin: 0;
		padding: 0;
		max-height: 70vh;
		overflow-y: auto;
	}

	.events li + li {
		border-top: 1px solid var(--border-1);
	}

	.event {
		display: flex;
		align-items: center;
		gap: var(--space-3);
		width: 100%;
		min-height: 64px;
		padding: var(--space-3) var(--space-4);
		border: 0;
		background: none;
		text-align: left;
		transition: background-color var(--motion-150) ease;
	}

	.event:hover {
		background: var(--surface-2);
	}

	.event[aria-current='true'] {
		background: var(--surface-2);
		box-shadow: inset 2px 0 0 var(--accent);
	}

	.event:focus-visible {
		outline-offset: -2px;
	}

	.event-text {
		display: flex;
		flex-direction: column;
		flex: 1;
		min-width: 0;
	}

	.event-title {
		font-size: var(--text-secondary);
		font-weight: var(--weight-medium);
	}

	.event-meta {
		text-align: right;
		white-space: nowrap;
	}

	.void {
		width: 32px;
		height: 32px;
		flex: none;
		border-radius: var(--radius-small);
		border: 1px dashed var(--border-2);
	}

	.back {
		display: none;
		margin-bottom: var(--space-4);
	}

	.choice .hint {
		display: block;
		font-size: var(--text-meta);
		color: var(--fg-3);
	}

	.preview {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
		padding-top: var(--space-4);
		border-top: 1px solid var(--border-1);
		font-size: var(--text-secondary);
	}

	.preview h3 {
		font-size: var(--text-body);
	}

	.preview dl {
		margin: 0;
	}

	.preview dt {
		font-weight: var(--weight-medium);
	}

	.preview dd {
		margin: 0;
		color: var(--fg-2);
	}

	@media (max-width: 767.98px) {
		.split {
			grid-template-columns: minmax(0, 1fr);
		}

		.split:not(.showing-detail) .detail,
		.split.showing-detail .list {
			display: none;
		}

		.back {
			display: inline-flex;
		}

		.detail {
			padding: var(--space-4);
		}
	}
</style>
