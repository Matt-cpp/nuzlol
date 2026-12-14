<!-- Pattern 2 — Détail : une run, ses joueurs, ses parties, son activité, ses statistiques et ses règles. -->
<script lang="ts">
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { ApiError, api } from '#lib/api.ts';
	import ChampionIcon from '#lib/components/ChampionIcon.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import Tabs from '#lib/components/Tabs.svelte';
	import MemberCard from '#lib/components/MemberCard.svelte';
	import RunStats from '#lib/components/RunStats.svelte';
	import Wheel from '#lib/components/Wheel.svelte';
	import { describe, gameOutcome, gameTypeLabel, queueName } from '#lib/feed.ts';
	import { champions, confirmation, session, toasts } from '#lib/state.svelte.ts';
	import type { Effect, Game, InviteCreated, MemberStats, RunSummary, RunView, SyncResult, WheelSpin } from '#lib/types.ts';

	const runId = $derived(page.params.id ?? '');

	let run = $state<RunView | null>(null);
	let games = $state<Game[]>([]);
	let feed = $state<Effect[]>([]);
	let stats = $state<MemberStats[]>([]);
	let connected = $state(false);
	let wheelQueue = $state<WheelSpin[]>([]);
	// Pendant une roue, la page n'est pas rafraîchie : le résultat ne doit pas apparaître
	// (roster, fil d'activité) avant la fin de l'animation.
	let refreshDeferred = false;
	let invite = $state<InviteCreated | null>(null);
	let busy = $state(false);
	let feedLimit = $state(40);

	const me = $derived(session.me?.user.id);
	const isOwner = $derived(run?.my_role === 'owner');
	const myMember = $derived(run?.members.find((m) => m.user_id === me));
	const isActiveRun = $derived(session.me?.user.active_run_id === runId);
	const names = $derived(
		Object.fromEntries((run?.members ?? []).map((m) => [m.user_id, m.display_name]))
	);
	const lines = $derived(
		feed
			.map((e) => describe(e, (id) => names[id] ?? 'Un joueur', (k) => champions.name(k)))
			.filter((l) => l !== null)
			.reverse()
	);
	const visibleGames = $derived(games.filter((g) => !(g.status === 'ignored' && g.reason === 'queue_not_counted')));
	const lastSeq = $derived(feed.at(-1)?.event_seq ?? 0);
	const rules = $derived(run?.ruleset);

	async function loadAll() {
		try {
			const [view, gameList, effects, statList] = await Promise.all([
				api.get<RunView>(`/runs/${runId}`),
				api.get<Game[]>(`/runs/${runId}/games`),
				api.get<Effect[]>(`/runs/${runId}/feed?limit=1000`),
				api.get<MemberStats[]>(`/runs/${runId}/stats`)
			]);
			run = view;
			games = gameList;
			feed = effects;
			stats = statList;
		} catch (error) {
			if (error instanceof ApiError && error.status === 404) {
				toasts.push('Run introuvable', 'error');
				goto('/runs');
			} else {
				toasts.error(error);
			}
		}
	}

	async function refreshAfterEffects() {
		const [view, gameList, effects, statList] = await Promise.all([
			api.get<RunView>(`/runs/${runId}`),
			api.get<Game[]>(`/runs/${runId}/games`),
			api.get<Effect[]>(`/runs/${runId}/feed?after_seq=${lastSeq}&limit=1000`),
			api.get<MemberStats[]>(`/runs/${runId}/stats`)
		]);
		run = view;
		games = gameList;
		stats = statList;
		const known = new Set(feed.map((e) => `${e.event_seq}-${e.idx}`));
		feed = [...feed, ...effects.filter((e) => !known.has(`${e.event_seq}-${e.idx}`))];
	}

	// Chargement initial + flux temps réel (SSE). EventSource se reconnecte tout seul ; à la
	// reconnexion on recharge tout, au cas où des messages auraient été manqués.
	$effect(() => {
		const id = runId;
		if (!id) return;
		loadAll();
		const source = new EventSource(`/api/runs/${id}/live`);
		source.addEventListener('ready', () => {
			if (connected === false && run) loadAll();
			connected = true;
		});
		source.addEventListener('effects', (event) => {
			const data = JSON.parse((event as MessageEvent<string>).data) as {
				effects: { type: string }[];
			};
			const spins = data.effects.filter((e) => e.type === 'wheel_spun') as unknown as WheelSpin[];
			if (spins.length || wheelQueue.length) {
				wheelQueue = [...wheelQueue, ...spins];
				refreshDeferred = true;
			} else {
				refreshAfterEffects().catch(() => {});
			}
		});
		source.addEventListener('presence', () => {
			if (wheelQueue.length) refreshDeferred = true;
			else refreshAfterEffects().catch(() => {});
		});
		source.addEventListener('rebuilt', () => loadAll());
		source.addEventListener('closed', () => source.close());
		source.onerror = () => (connected = false);
		return () => source.close();
	});

	async function act(action: () => Promise<unknown>, success?: string) {
		busy = true;
		try {
			await action();
			if (success) toasts.push(success, 'success');
			await refreshAfterEffects();
		} catch (error) {
			toasts.error(error);
		} finally {
			busy = false;
		}
	}

	const start = () => act(() => api.post(`/runs/${runId}/start`), 'La run est lancée !');
	const pickStarter = (champion: number) =>
		act(() => api.post(`/runs/${runId}/starter`, { champion }), `${champions.name(champion)} est ton starter`);
	const makeActive = () =>
		act(async () => {
			await api.put('/me/active-run', { run_id: runId });
			await session.refresh();
		}, 'Tes parties comptent maintenant pour cette run');

	// Pause : les parties que le joueur commence pendant une pause ne comptent pas.
	const canPause = $derived(run?.status === 'active' && !!myMember && !myMember.eliminated);
	const pause = () => act(() => api.post(`/runs/${runId}/pause`), 'Pause activée : tes parties ne comptent plus');
	const resume = () =>
		act(() => api.post(`/runs/${runId}/resume`), 'Pause terminée : tes parties comptent à nouveau');

	// Synchronisation manuelle : au cas où une fin de partie n'aurait pas encore été vue.
	let syncing = $state(false);

	function syncMessage(result: SyncResult): string {
		const plural = (n: number, word: string) => `${n} partie${n > 1 ? 's' : ''} ${word}${n > 1 ? 's' : ''}`;
		const parts: string[] = [];
		if (result.processed) parts.push(plural(result.processed, 'traitée'));
		if (result.waiting) parts.push(`${plural(result.waiting, 'terminée')} mais pas encore publiée${result.waiting > 1 ? 's' : ''} par Riot : réessaie dans une minute`);
		if (!parts.length && result.in_game) parts.push('Partie en cours : elle sera traitée à sa fin');
		return parts.join(' · ') || 'Tout est à jour';
	}

	async function sync() {
		syncing = true;
		try {
			const result = await api.post<SyncResult>(`/runs/${runId}/sync`);
			toasts.push(syncMessage(result), result.waiting ? 'info' : 'success');
			await refreshAfterEffects();
		} catch (error) {
			toasts.error(error);
		} finally {
			syncing = false;
		}
	}

	async function restart() {
		const ok = await confirmation.ask({
			title: `Relancer « ${run?.name ?? 'la run'} » ?`,
			body: 'Une nouvelle run repart du choix du starter, avec les mêmes joueurs et les mêmes règles. Celle-ci reste consultable.',
			confirmLabel: 'Relancer la run',
			tone: 'primary'
		});
		if (!ok) return;
		try {
			const next = await api.post<RunSummary>(`/runs/${runId}/restart`);
			await session.refresh();
			goto(`/runs/${next.id}`);
		} catch (error) {
			toasts.error(error);
		}
	}

	async function createInvite() {
		try {
			invite = await api.post<InviteCreated>(`/runs/${runId}/invites`, {});
		} catch (error) {
			toasts.error(error);
		}
	}

	const inviteUrl = $derived(invite ? `${location.origin}/invite/${invite.code}` : '');

	async function copyInvite() {
		await navigator.clipboard.writeText(inviteUrl);
		toasts.push('Lien d’invitation copié', 'success');
	}

	function closeWheel() {
		wheelQueue = wheelQueue.slice(1);
		if (!wheelQueue.length && refreshDeferred) {
			refreshDeferred = false;
			refreshAfterEffects().catch(() => {});
		}
	}

	function replay(game: Game) {
		const effect = feed.find(
			(e) => e.type === 'wheel_spun' && e.payload.match_id === game.match_id && e.payload.member_id === game.member_user_id
		);
		if (effect) wheelQueue = [...wheelQueue, effect.payload as unknown as WheelSpin];
	}

	function hasWheel(game: Game): boolean {
		return feed.some((e) => e.type === 'wheel_spun' && e.payload.match_id === game.match_id && e.payload.member_id === game.member_user_id);
	}

	const STATUS = { lobby: 'En préparation', active: 'En cours', finished: 'Terminée' } as const;
	const tabs = $derived([
		{ id: 'joueurs', label: 'Joueurs', count: run?.members.length },
		{ id: 'parties', label: 'Parties', count: visibleGames.length },
		{ id: 'activite', label: 'Activité' },
		{ id: 'stats', label: 'Statistiques' },
		{ id: 'regles', label: 'Règles' }
	]);
	const totalKills = (game: Game) => Object.values(game.kills).reduce((a, b) => a + b, 0);

	const date = (iso: string) =>
		new Date(iso).toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
</script>

{#if run}
	{@const r = run}
	<div class="page">
		<header class="page-head">
			<div class="titles">
				<nav class="crumbs" aria-label="Fil d'Ariane">
					<a href="/runs">Mes runs</a><Icon name="chevronRight" size={12} /><span aria-current="page">{run.name}</span>
				</nav>
				<h1>{run.name}</h1>
				<div class="meta-line">
					<span class="status" class:success={run.status === 'active'} class:hollow={run.status === 'lobby'}>{STATUS[run.status]}</span>
					<span>{run.kind === 'solo' ? 'Solo' : `Équipe · ${run.members.length} joueurs`}</span>
					<span>Règles : {run.ruleset.name}</span>
					{#if isActiveRun && run.status !== 'finished'}<span class="status accent">Run active</span>{/if}
					{#if run.status !== 'finished'}
						<span class="live" class:on={connected} aria-live="polite">{connected ? 'Mises à jour en direct' : 'Reconnexion au direct…'}</span>
					{/if}
				</div>
			</div>
			<div class="actions">
				{#if run.status !== 'finished' && !isActiveRun}
					<button class="btn" onclick={makeActive} disabled={busy}>Jouer pour cette run</button>
				{/if}
				{#if run.status === 'active'}
					<button class="btn" onclick={sync} disabled={syncing} aria-busy={syncing}>
						{#if !syncing}<Icon name="refresh" />{/if}Synchroniser les parties
					</button>
				{/if}
				{#if canPause}
					{#if myMember?.paused_since}
						<button class="btn" onclick={resume} disabled={busy}>Reprendre</button>
					{:else}
						<button class="btn" onclick={pause} disabled={busy}>Mettre en pause</button>
					{/if}
				{/if}
				{#if isOwner && run.kind === 'team' && run.status !== 'finished'}
					<button class="btn" onclick={createInvite}>Inviter des joueurs</button>
				{/if}
				{#if isOwner && run.status !== 'lobby'}
					<a class="btn ghost" href="/runs/{run.id}/admin">Corriger les parties</a>
				{/if}
				{#if isOwner && run.status === 'lobby'}
					<button class="btn primary" onclick={start} disabled={busy} aria-busy={busy}>Lancer la run</button>
				{/if}
				{#if isOwner && run.status === 'finished'}
					<button class="btn primary" onclick={restart}>Relancer la run</button>
				{/if}
			</div>
		</header>

		{#if canPause && myMember?.paused_since}
			<div class="callout warning paused" role="status">
				<p>
					<strong>Tu es en pause</strong> depuis le {date(myMember.paused_since)} : les parties que tu lances ne
					comptent pas pour cette run.
				</p>
				<button class="btn small" onclick={resume} disabled={busy}>Reprendre</button>
			</div>
		{/if}

		{#if invite}
			<div class="callout accent invite">
				<span>Lien d'invitation, valable 7 jours :</span>
				<code>{inviteUrl}</code>
				<button class="btn small" onclick={copyInvite}><Icon name="copy" />Copier le lien</button>
			</div>
		{/if}

		{#if run.status === 'lobby'}
			<p class="callout">
				La run n'a pas encore commencé.
				{isOwner ? 'Invite tes amis si besoin, puis lance-la : chacun recevra ses starters.' : "L'owner va bientôt la lancer."}
			</p>
		{/if}

		{#if run.status === 'finished'}
			<div class="callout danger ended">
				<p><strong>Run terminée</strong> : plus aucun champion vivant.</p>
				<p class="muted">Graine du hasard, révélée pour vérifier les tirages : <code class="seed">{run.seed}</code></p>
				{#if run.previous_run_id}<a href="/runs/{run.previous_run_id}">Voir la run précédente</a>{/if}
			</div>
		{/if}

		{#if myMember?.starter_offer}
			<section class="panel starter" aria-labelledby="starter-title">
				<div class="stack-tight">
					<h2 id="starter-title">Choisis ton starter</h2>
					<p class="muted">Ce sera ton premier champion vivant. Choisis bien : une défaite et il meurt.</p>
				</div>
				<div class="offer">
					{#each myMember.starter_offer as key (key)}
						<button class="pick" onclick={() => pickStarter(key)} disabled={busy} aria-label="Choisir {champions.name(key)}">
							<ChampionIcon {key} size={80} label />
						</button>
					{/each}
				</div>
			</section>
		{/if}

		<Tabs {tabs} label="Sections de la run">
			{#snippet children(tab)}
				{#if tab === 'joueurs'}
					<div class="members">
						{#each r.members as member (member.user_id)}
							<MemberCard {member} runStatus={r.status} isMe={member.user_id === me} />
						{/each}
					</div>
				{:else if tab === 'parties'}
					<div class="table-frame">
						{#if visibleGames.length}
							<div class="table-scroll">
								<table class="data">
									<thead>
										<tr>
											<th scope="col" aria-sort="descending">Date</th>
											{#if r.kind === 'team'}<th scope="col">Joueur</th>{/if}
											<th scope="col">Champion</th>
											<th scope="col">Type</th>
											<th scope="col">Résultat</th>
											<th scope="col" class="num">Kills</th>
											<th scope="col">Captures</th>
										</tr>
									</thead>
									<tbody>
										{#each visibleGames as game (game.match_id + game.member_user_id)}
											{@const outcome = gameOutcome(game)}
											<tr>
												<td class="nowrap">{date(game.occurred_at)}<div class="meta">{queueName(game.queue_id)}</div></td>
												{#if r.kind === 'team'}<td>{names[game.member_user_id] ?? '—'}</td>{/if}
												<td>
													{#if game.champion_key}
														<span class="champ"><ChampionIcon key={game.champion_key} size={28} />{champions.name(game.champion_key)}</span>
													{/if}
												</td>
												<td class:tone-capture={game.game_type === 'capture'} class:muted={game.game_type !== 'capture'}>{gameTypeLabel(game.game_type)}</td>
												<td>
													<span class="status" class:success={outcome.tone === 'win'} class:danger={outcome.tone === 'loss'}>{outcome.label}</span>
													{#if game.manual}<span class="meta manual">saisie manuelle</span>{/if}
												</td>
												<td class="num">{totalKills(game)}</td>
												<td>
													<div class="captures">
														{#each game.captured as key (key)}<ChampionIcon {key} size={28} />{/each}
														{#if hasWheel(game)}
															<button class="icon-btn small" onclick={() => replay(game)} aria-label="Revoir la roue" data-tooltip="Revoir la roue">
																<Icon name="replay" />
															</button>
														{/if}
														{#if !game.captured.length && !hasWheel(game)}<span class="meta">—</span>{/if}
													</div>
												</td>
											</tr>
										{/each}
									</tbody>
								</table>
							</div>
						{:else}
							<div class="empty">
								<h3>Aucune partie pour l'instant</h3>
								<p>Les parties classées et normales des joueurs sont détectées automatiquement à leur fin, puis appliquées au roster.</p>
								{#if r.status === 'active'}
									<button class="btn" onclick={sync} disabled={syncing} aria-busy={syncing}>Synchroniser les parties</button>
								{/if}
							</div>
						{/if}
					</div>
				{:else if tab === 'activite'}
					{#if lines.length}
						<ol class="feed">
							{#each lines.slice(0, feedLimit) as line (line.key)}
								<li class={line.tone ?? ''}>
									<span class="dot" aria-hidden="true"></span>
									<span class="text">{line.text}</span>
									<time datetime={line.when}>{date(line.when)}</time>
								</li>
							{/each}
						</ol>
						{#if lines.length > feedLimit}
							<button class="btn more" onclick={() => (feedLimit += 40)}>Afficher plus d'activité</button>
						{/if}
					{:else}
						<div class="panel empty">
							<h3>Aucune activité</h3>
							<p>Starters, captures, morts et fins de partie s'afficheront ici au fil de la r.</p>
						</div>
					{/if}
				{:else if tab === 'stats'}
					{#if stats.some((s) => s.champions.length)}
						<RunStats {stats} {names} />
					{:else}
						<div class="panel empty">
							<h3>Pas encore de statistiques</h3>
							<p>Les statistiques par champion apparaissent après la première partie comptée.</p>
						</div>
					{/if}
				{:else if tab === 'regles' && rules}
					<div class="panel rules">
						<dl>
							<div><dt>Starters proposés</dt><dd>{rules.starter?.pool_size}</dd></div>
							<div>
								<dt>Parties de capture</dt>
								<dd>Une toutes les {rules.game_type?.capture_every} parties valides{r.kind === 'team' && rules.game_type?.counter_scope === 'team' ? " (compteur partagé par l'équipe)" : ''}</dd>
							</div>
							<div>
								<dt>Drops</dt>
								<dd>
									{#if rules.drops?.enabled}
										{Math.round(Number(rules.drops?.chance_per_kill ?? 0) * 100)} % par kill sur le champion tué{rules.drops?.in_capture_games ? ', aussi en partie de capture' : ''}
									{:else}
										Désactivés
									{/if}
								</dd>
							</div>
							<div><dt>Roue</dt><dd>{rules.wheel?.weighting === 'kills' ? 'Pondérée par le nombre de kills' : 'Chances égales'}</dd></div>
							<div><dt>Captures d'une partie perdue</dt><dd>{rules.loss?.keep_captures ? 'Gardées' : 'Annulées'}</dd></div>
							<div><dt>Champion hors roster</dt><dd>{rules.off_roster?.kill_random_champion ? 'Un champion vivant au hasard meurt' : 'Partie ignorée'}</dd></div>
						</dl>
						<p class="meta">Empreinte de la graine, publiée au lancement : <code class="seed">{r.seed_commitment}</code></p>
					</div>
				{/if}
			{/snippet}
		</Tabs>
	</div>

	{#if wheelQueue[0]}
		{@const spin = wheelQueue[0]}
		<Wheel {spin} playerName={names[spin.member_id] ?? 'Un joueur'} onclose={closeWheel} />
	{/if}
{:else}
	<div class="page" aria-busy="true" aria-label="Chargement de la run">
		<div class="skeleton" style="height: 72px; width: min(480px, 100%)"></div>
		<div class="skeleton" style="height: 44px"></div>
		<div class="members">
			<div class="skeleton" style="height: 320px"></div>
			<div class="skeleton" style="height: 320px"></div>
		</div>
	</div>
{/if}

<style>
	.live {
		display: inline-flex;
		align-items: center;
		gap: var(--space-2);
		color: var(--fg-3);
	}

	.live::before {
		content: '';
		width: 8px;
		height: 8px;
		border-radius: 50%;
		border: 1.5px solid var(--fg-3);
	}

	.live.on {
		color: var(--fg-2);
	}

	.live.on::before {
		border-color: var(--success);
		background: var(--success);
	}

	.invite code {
		padding: var(--space-1) var(--space-2);
		border-radius: var(--radius-small);
		background: var(--surface-sunken);
		overflow-wrap: anywhere;
	}

	.paused p {
		flex: 1 1 24ch;
	}

	.ended {
		flex-direction: column;
		align-items: flex-start;
	}

	.starter {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		border-color: color-mix(in srgb, var(--accent) 40%, transparent);
	}

	.stack-tight {
		display: flex;
		flex-direction: column;
		gap: var(--space-1);
	}

	.offer {
		display: flex;
		gap: var(--space-4);
		flex-wrap: wrap;
	}

	.pick {
		padding: var(--space-3) var(--space-4) var(--space-2);
		border: 1px solid var(--border-2);
		border-radius: var(--radius);
		background: var(--surface-2);
		transition:
			border-color var(--motion-150) ease,
			transform var(--motion-150) var(--ease-out);
	}

	.pick:hover:not(:disabled) {
		border-color: var(--accent);
		transform: translateY(-2px);
	}

	.members {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr));
		gap: var(--space-4);
	}

	.nowrap {
		white-space: nowrap;
	}

	.champ {
		display: inline-flex;
		align-items: center;
		gap: var(--space-2);
		white-space: nowrap;
	}

	.manual {
		display: block;
	}

	.captures {
		display: flex;
		align-items: center;
		gap: var(--space-1);
	}

	.feed {
		list-style: none;
		margin: 0;
		padding: 0 var(--space-4);
		max-width: 760px;
		background: var(--surface-1);
		border: 1px solid var(--border-1);
		border-radius: var(--radius);
		box-shadow: var(--edge);
	}

	.feed li:last-child {
		border-bottom: 0;
	}

	.feed li {
		display: grid;
		grid-template-columns: 16px 1fr auto;
		align-items: baseline;
		gap: var(--space-3);
		padding: var(--space-3) 0;
		border-bottom: 1px solid var(--border-1);
		font-size: var(--text-secondary);
	}

	.feed .dot {
		width: 8px;
		height: 8px;
		border-radius: 50%;
		background: var(--fg-3);
		justify-self: center;
		align-self: center;
	}

	.feed time {
		color: var(--fg-3);
		font-size: var(--text-meta);
		white-space: nowrap;
	}

	.feed .capture .dot {
		background: var(--capture);
	}

	.feed .loss .dot {
		background: var(--danger);
	}

	.feed .warn .dot {
		background: var(--warning);
	}

	.feed .win .dot {
		background: var(--success);
	}

	.feed .capture .text {
		color: var(--capture);
	}

	.feed .loss .text {
		color: var(--danger);
	}

	.feed .warn .text {
		color: var(--warning);
	}

	.feed .win .text {
		color: var(--success);
	}

	.more {
		margin-top: var(--space-4);
	}

	.rules {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		max-width: 760px;
	}

	dl {
		margin: 0;
		display: grid;
	}

	dl div {
		display: grid;
		grid-template-columns: minmax(0, 220px) 1fr;
		gap: var(--space-4);
		padding: var(--space-3) 0;
		border-bottom: 1px solid var(--border-1);
		font-size: var(--text-secondary);
	}

	dt {
		color: var(--fg-2);
	}

	dd {
		margin: 0;
	}

	.seed {
		font-size: var(--text-meta);
		overflow-wrap: anywhere;
	}

	@media (max-width: 767.98px) {
		.feed li {
			grid-template-columns: 16px 1fr;
		}

		.feed time {
			grid-column: 2;
		}

		dl div {
			grid-template-columns: 1fr;
			gap: var(--space-1);
		}
	}
</style>
