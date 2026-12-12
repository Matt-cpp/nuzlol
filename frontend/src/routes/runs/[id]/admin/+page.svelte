<!-- Outils de l'owner : saisie manuelle d'une partie et correction du journal (avec aperçu). -->
<script lang="ts">
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { api, errorMessage } from '#lib/api.ts';
	import ChampionIcon from '#lib/components/ChampionIcon.svelte';
	import ChampionSelect from '#lib/components/ChampionSelect.svelte';
	import KillsEditor from '#lib/components/KillsEditor.svelte';
	import { QUEUES, queueName } from '#lib/feed.ts';
	import { champions, toasts } from '#lib/state.svelte.ts';
	import type { CorrectionPreview, RunEvent, RunView } from '#lib/types.ts';

	const runId = $derived(page.params.id ?? '');
	let run = $state<RunView | null>(null);
	let events = $state<RunEvent[]>([]);

	// Saisie manuelle
	let formKey = $state(0);
	let manual = $state({ member_id: '', champion: 0, queue_id: 420, win: true, remake: false, kills: {} as Record<string, number>, reason: '' });

	// Correction en cours
	let editing = $state<RunEvent | null>(null);
	let draft = $state<Record<string, unknown> | null>(null);
	let voiding = $state(false);
	let preview = $state<CorrectionPreview | null>(null);
	let reason = $state('');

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
			toasts.push(errorMessage(error), 'error');
			goto('/runs');
		}
	}

	$effect(() => {
		if (runId) load();
	});

	async function submitManual(event: SubmitEvent) {
		event.preventDefault();
		try {
			await api.post(`/runs/${runId}/manual-games`, manual);
			toasts.push('Partie enregistrée', 'success');
			manual = { ...manual, champion: 0, kills: {}, reason: '' };
			formKey += 1;
			await load();
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	function startEdit(event: RunEvent) {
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
			toasts.push(errorMessage(error), 'error');
		}
	}

	async function apply() {
		if (!editing) return;
		try {
			await api.post(`/runs/${runId}/corrections`, { target_seq: editing.seq, payload: payload(), reason });
			toasts.push('Correction appliquée', 'success');
			editing = null;
			preview = null;
			await load();
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	const date = (iso: string) => new Date(iso).toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
	const killTotal = (p: Record<string, unknown> | null) =>
		p ? Object.values((p.kills as Record<string, number>) ?? {}).reduce((a, b) => a + b, 0) : 0;
	const diffNames = (keys: number[]) => keys.map((k) => champions.name(k)).join(', ') || '—';
</script>

<p><a href="/runs/{runId}">← Retour à la run</a></p>
<h1>Corrections {run ? `— ${run.name}` : ''}</h1>
<p class="muted">Chaque saisie et chaque correction est enregistrée avec ta raison, et visible dans le journal. Le journal d'origine n'est jamais effacé.</p>

{#if run}
	<div class="layout">
		<section class="card">
			<h2>Parties enregistrées</h2>
			{#if gameEvents.length}
				<ul class="events">
					{#each gameEvents as event (event.seq)}
						{@const p = event.payload}
						<li class:active={editing?.seq === event.seq}>
							<div class="summary">
								{#if p}
									<ChampionIcon key={Number(p.champion)} size={30} />
									<div>
										<strong>{names[String(p.member_id)] ?? 'Joueur'}</strong> ·
										<span class="badge" class:win={p.win && !p.remake} class:loss={!p.win && !p.remake}>
											{p.remake ? 'Remake' : p.win ? 'Victoire' : 'Défaite'}
										</span>
										<span class="faint">{queueName(Number(p.queue_id))} · {killTotal(p)} kill(s){p.manual ? ' · manuelle' : ''}</span>
									</div>
								{:else}
									<span class="badge">Annulée</span>
								{/if}
							</div>
							<div class="meta">
								<span class="faint">#{event.seq} · {date(event.occurred_at)}</span>
								{#if event.corrected}<span class="badge gold" title={event.reason ?? ''}>Corrigée</span>{/if}
								<button class="btn small" onclick={() => startEdit(event)}>Corriger</button>
							</div>
						</li>
					{/each}
				</ul>
			{:else}
				<p class="muted">Aucune partie pour l'instant.</p>
			{/if}
		</section>

		<div class="stack">
			{#if editing}
				<section class="card editor">
					<h2>Corriger la partie #{editing.seq}</h2>
					<label class="row"><input type="checkbox" bind:checked={voiding} /> Annuler cette partie (elle ne compte plus du tout)</label>
					{#if !voiding && draft}
						<div class="row">
							<label class="row"><input type="radio" bind:group={draft.win} value={true} /> Victoire</label>
							<label class="row"><input type="radio" bind:group={draft.win} value={false} /> Défaite</label>
							<label class="row"><input type="checkbox" bind:checked={() => Boolean(draft?.remake), (v) => draft && (draft.remake = v)} /> Remake</label>
						</div>
						<div class="field">
							<span>Champion joué</span>
							<ChampionSelect bind:value={() => Number(draft?.champion ?? 0), (v) => draft && (draft.champion = v)} label="Champion joué" />
						</div>
						<div class="field">
							<span>Champions tués</span>
							{#key editing.seq}
								<KillsEditor bind:kills={() => (draft?.kills as Record<string, number>) ?? {}, (v) => draft && (draft.kills = v)} />
							{/key}
						</div>
					{/if}
					<div class="row">
						<button class="btn" onclick={showPreview}>Voir les conséquences</button>
						<button class="btn ghost" onclick={() => (editing = null)}>Fermer</button>
					</div>

					{#if preview}
						<div class="preview">
							{#if !preview.has_changes}
								<p class="muted">Aucun changement sur les rosters ni sur le statut de la run.</p>
							{/if}
							{#if preview.status_before !== preview.status_after}
								<p>Statut de la run : <strong>{preview.status_before}</strong> → <strong>{preview.status_after}</strong></p>
							{/if}
							{#each preview.members as diff (diff.member_id)}
								<p>
									<strong>{names[diff.member_id] ?? 'Joueur'}</strong><br />
									Vivants : {diffNames(diff.alive_before)} → {diffNames(diff.alive_after)}<br />
									Morts : {diffNames(diff.dead_before)} → {diffNames(diff.dead_after)}
								</p>
							{/each}
							{#each preview.skipped as skip (skip.seq)}
								<p class="warn">L'événement #{skip.seq} ({skip.type}) ne s'appliquera plus : {skip.message}</p>
							{/each}
							<label class="field">
								<span>Raison (obligatoire)</span>
								<input type="text" bind:value={reason} maxlength="500" placeholder="ex. défaite mal détectée" />
							</label>
							<button class="btn primary" onclick={apply} disabled={!reason.trim()}>Appliquer la correction</button>
						</div>
					{/if}
				</section>
			{/if}

			<form class="card stack" onsubmit={submitManual}>
				<h2>Saisir une partie manquante</h2>
				<p class="faint">Si le worker n'a pas pu récupérer une partie, tu peux l'entrer ici.</p>
				<label class="field">
					<span>Joueur</span>
					<select bind:value={manual.member_id}>
						{#each run.members as member (member.user_id)}
							<option value={member.user_id}>{member.display_name}</option>
						{/each}
					</select>
				</label>
				<div class="field">
					<span>Champion joué</span>
					<ChampionSelect bind:value={manual.champion} label="Champion joué" />
				</div>
				<label class="field">
					<span>File</span>
					<select bind:value={manual.queue_id}>
						{#each Object.entries(QUEUES) as [id, label] (id)}
							<option value={Number(id)}>{label}</option>
						{/each}
					</select>
				</label>
				<div class="row">
					<label class="row"><input type="radio" bind:group={manual.win} value={true} /> Victoire</label>
					<label class="row"><input type="radio" bind:group={manual.win} value={false} /> Défaite</label>
					<label class="row"><input type="checkbox" bind:checked={manual.remake} /> Remake</label>
				</div>
				<div class="field">
					<span>Champions tués</span>
					{#key formKey}<KillsEditor bind:kills={manual.kills} />{/key}
				</div>
				<label class="field">
					<span>Raison (obligatoire)</span>
					<input type="text" bind:value={manual.reason} required maxlength="500" placeholder="ex. partie non détectée" />
				</label>
				<button class="btn primary" type="submit" disabled={!manual.champion || !manual.reason.trim()}>Enregistrer la partie</button>
			</form>
		</div>
	</div>
{/if}

<style>
	.layout {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 420px);
		gap: 1rem;
		align-items: start;
		margin-top: 1rem;
	}

	.events {
		list-style: none;
		padding: 0;
		margin: 0;
		display: grid;
		gap: 0.5rem;
	}

	.events li {
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 0.75rem;
		padding: 0.6rem 0.7rem;
		border: 1px solid var(--line);
		border-radius: var(--radius-small);
		flex-wrap: wrap;
	}

	.events li.active {
		border-color: var(--gold);
	}

	.summary,
	.meta {
		display: flex;
		align-items: center;
		gap: 0.6rem;
		flex-wrap: wrap;
	}

	.field {
		display: flex;
		flex-direction: column;
		gap: 0.3rem;
	}

	.field > span {
		color: var(--text-dim);
		font-size: 0.9rem;
	}

	.editor {
		display: grid;
		gap: 0.9rem;
		border-color: var(--gold);
	}

	.preview {
		border-top: 1px solid var(--line);
		padding-top: 0.8rem;
		display: grid;
		gap: 0.6rem;
	}

	.preview p {
		margin: 0;
	}

	.warn {
		color: var(--warn);
	}

	@media (max-width: 900px) {
		.layout {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
