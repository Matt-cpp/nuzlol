<script lang="ts">
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { ApiError, api, errorMessage } from '#lib/api.ts';
	import ChampionIcon from '#lib/components/ChampionIcon.svelte';
	import MemberCard from '#lib/components/MemberCard.svelte';
	import RunStats from '#lib/components/RunStats.svelte';
	import Wheel from '#lib/components/Wheel.svelte';
	import { describe, gameOutcome, gameTypeLabel, queueName } from '#lib/feed.ts';
	import { champions, session, toasts } from '#lib/state.svelte.ts';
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
				toasts.push(errorMessage(error), 'error');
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
			toasts.push(errorMessage(error), 'error');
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
			toasts.push(errorMessage(error), 'error');
		} finally {
			syncing = false;
		}
	}

	async function restart() {
		if (!confirm('Relancer la run ? Une nouvelle run repart du choix du starter, avec les mêmes joueurs et les mêmes règles.')) return;
		try {
			const next = await api.post<RunSummary>(`/runs/${runId}/restart`);
			await session.refresh();
			goto(`/runs/${next.id}`);
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	async function createInvite() {
		try {
			invite = await api.post<InviteCreated>(`/runs/${runId}/invites`, {});
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	const inviteUrl = $derived(invite ? `${location.origin}/invite/${invite.code}` : '');

	async function copyInvite() {
		await navigator.clipboard.writeText(inviteUrl);
		toasts.push('Lien copié', 'success');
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

	const date = (iso: string) =>
		new Date(iso).toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
</script>

{#if run}
	<header class="head">
		<div>
			<h1>{run.name}</h1>
			<p class="row">
				<span class="badge">{run.kind === 'solo' ? 'Solo' : `Équipe · ${run.members.length} joueurs`}</span>
				<span class="badge" class:loss={run.status === 'finished'} class:win={run.status === 'active'}>
					{{ lobby: 'En préparation', active: 'En cours', finished: 'Terminée' }[run.status]}
				</span>
				<span class="badge" title="Ruleset figé au lancement">{run.ruleset.name}</span>
				<span class="badge live-indicator" class:on={connected} title="Mises à jour en temps réel">
					{connected ? '● En direct' : '○ Reconnexion…'}
				</span>
			</p>
		</div>
		<div class="row">
			{#if run.status !== 'finished' && !isActiveRun}
				<button class="btn" onclick={makeActive} disabled={busy}>Jouer pour cette run</button>
			{:else if isActiveRun && run.status !== 'finished'}
				<span class="badge capture">Run active</span>
			{/if}
			{#if isOwner && run.kind === 'team' && run.status !== 'finished'}
				<button class="btn" onclick={createInvite}>Inviter</button>
			{/if}
			{#if isOwner && run.status === 'lobby'}
				<button class="btn primary" onclick={start} disabled={busy}>Lancer la run</button>
			{/if}
			{#if isOwner && run.status === 'finished'}
				<button class="btn primary" onclick={restart}>Relancer la run</button>
			{/if}
			{#if run.status === 'active'}
				<button class="btn" onclick={sync} disabled={syncing} title="Récupérer tout de suite les parties terminées des joueurs de la run">
					{syncing ? 'Synchronisation…' : 'Synchroniser'}
				</button>
			{/if}
			{#if isOwner && run.status !== 'lobby'}
				<a class="btn ghost" href="/runs/{run.id}/admin">Corrections</a>
			{/if}
		</div>
	</header>

	{#if invite}
		<div class="card invite row">
			<span>Lien d'invitation (valable 7 jours) :</span>
			<code>{inviteUrl}</code>
			<button class="btn small" onclick={copyInvite}>Copier</button>
		</div>
	{/if}

	{#if run.status === 'lobby'}
		<p class="card muted">
			La run n'a pas encore commencé.
			{isOwner ? 'Invite tes amis si besoin, puis lance-la : chacun recevra ses starters.' : "L'owner va bientôt la lancer."}
		</p>
	{/if}

	{#if myMember?.starter_offer}
		<section class="card starter">
			<h2>Choisis ton starter</h2>
			<p class="muted">Ce sera ton premier champion vivant. Choisis bien : une défaite et il meurt.</p>
			<div class="offer">
				{#each myMember.starter_offer as key (key)}
					<button class="pick" onclick={() => pickStarter(key)} disabled={busy}>
						<ChampionIcon {key} size={84} label />
					</button>
				{/each}
			</div>
		</section>
	{/if}

	{#if run.status === 'finished'}
		<section class="card ended">
			<h2>Run terminée</h2>
			<p class="muted">
				Plus aucun champion vivant. Graine du hasard révélée pour vérifier les tirages :
				<code class="seed">{run.seed}</code>
			</p>
			{#if run.previous_run_id}<p class="faint"><a href="/runs/{run.previous_run_id}">Run précédente</a></p>{/if}
		</section>
	{/if}

	<section class="members" aria-label="Joueurs">
		{#each run.members as member (member.user_id)}
			<MemberCard {member} runStatus={run.status} isMe={member.user_id === me} />
		{/each}
	</section>

	<div class="columns">
		<section class="card">
			<h2>Historique des parties</h2>
			{#if visibleGames.length}
				<div class="table-wrap">
					<table>
						<thead>
							<tr>
								<th scope="col">Date</th>
								{#if run.kind === 'team'}<th scope="col">Joueur</th>{/if}
								<th scope="col">Champion</th>
								<th scope="col">Type</th>
								<th scope="col">Résultat</th>
								<th scope="col">Kills</th>
								<th scope="col">Captures</th>
							</tr>
						</thead>
						<tbody>
							{#each visibleGames as game (game.match_id + game.member_user_id)}
								{@const outcome = gameOutcome(game)}
								<tr>
									<td class="faint">{date(game.occurred_at)}<br />{queueName(game.queue_id)}</td>
									{#if run.kind === 'team'}<td>{names[game.member_user_id] ?? '—'}</td>{/if}
									<td>{#if game.champion_key}<ChampionIcon key={game.champion_key} size={30} />{/if}</td>
									<td><span class="badge" class:capture={game.game_type === 'capture'}>{gameTypeLabel(game.game_type)}</span></td>
									<td><span class="badge {outcome.tone}">{outcome.label}</span>{#if game.manual}<span class="faint manual">manuel</span>{/if}</td>
									<td>{Object.values(game.kills).reduce((a, b) => a + b, 0)}</td>
									<td>
										<div class="captures">
											{#each game.captured as key (key)}<ChampionIcon {key} size={26} />{/each}
											{#if hasWheel(game)}
												<button class="btn small ghost" onclick={() => replay(game)} title="Revoir la roue" aria-label="Revoir la roue">🎡</button>
											{/if}
										</div>
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{:else}
				<p class="muted">Aucune partie pour l'instant. Lance une partie : elle sera détectée automatiquement.</p>
			{/if}
		</section>

		<aside class="card feed">
			<h2>Activité</h2>
			<ol>
				{#each lines.slice(0, 60) as line (line.key)}
					<li class={line.tone ?? ''}>
						<span class="icon" aria-hidden="true">{line.icon}</span>
						<span>{line.text}</span>
						<time class="faint" datetime={line.when}>{date(line.when)}</time>
					</li>
				{/each}
			</ol>
		</aside>
	</div>

	{#if stats.some((s) => s.champions.length)}
		<section class="card stats">
			<h2>Statistiques</h2>
			<RunStats {stats} {names} />
		</section>
	{/if}

	{#if rules}
		<details class="card rules">
			<summary>Règles de cette run</summary>
			<ul>
				<li>Starters proposés : {rules.starter?.pool_size}</li>
				<li>Une partie de capture toutes les {rules.game_type?.capture_every} parties valides{run.kind === 'team' && rules.game_type?.counter_scope === 'team' ? " (compteur partagé par l'équipe)" : ''}</li>
				<li>
					{#if rules.drops?.enabled}
						Drop : {Math.round(Number(rules.drops?.chance_per_kill ?? 0) * 100)} % par kill sur le champion tué{rules.drops?.in_capture_games ? ', aussi en partie de capture' : ''}
					{:else}
						Drops désactivés
					{/if}
				</li>
				<li>Roue : {rules.wheel?.weighting === 'kills' ? 'pondérée par le nombre de kills' : 'chances égales'}</li>
				<li>Captures d'une partie perdue : {rules.loss?.keep_captures ? 'gardées' : 'annulées'}</li>
				<li>Champion hors roster : {rules.off_roster?.kill_random_champion ? 'un champion vivant au hasard meurt' : 'partie ignorée'}</li>
			</ul>
			<p class="faint">Empreinte de la graine (publiée au lancement) : <code class="seed">{run.seed_commitment}</code></p>
		</details>
	{/if}

	{#if wheelQueue[0]}
		{@const spin = wheelQueue[0]}
		<Wheel {spin} playerName={names[spin.member_id] ?? 'Un joueur'} onclose={closeWheel} />
	{/if}
{:else}
	<p class="muted">Chargement de la run…</p>
{/if}

<style>
	.head {
		display: flex;
		justify-content: space-between;
		align-items: flex-start;
		gap: 1rem;
		flex-wrap: wrap;
		margin-bottom: 1.25rem;
	}

	.head p {
		margin: 0;
	}

	.live-indicator.on {
		color: var(--win);
	}

	.invite,
	.starter,
	.ended {
		margin-bottom: 1.25rem;
	}

	.invite code {
		background: var(--bg-sunken);
		padding: 0.25rem 0.5rem;
		border-radius: 6px;
		overflow-wrap: anywhere;
	}

	.offer {
		display: flex;
		gap: 1.5rem;
		flex-wrap: wrap;
		margin-top: 1rem;
	}

	.pick {
		background: none;
		border: 2px solid var(--line-strong);
		border-radius: var(--radius);
		padding: 0.8rem 1rem 0.5rem;
		transition:
			border-color 0.15s,
			transform 0.15s;
	}

	.pick:hover:not(:disabled) {
		border-color: var(--gold-strong);
		transform: translateY(-2px);
	}

	.members {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
		gap: 1rem;
		margin-bottom: 1.5rem;
	}

	.columns {
		display: grid;
		grid-template-columns: minmax(0, 1fr) 340px;
		gap: 1rem;
		align-items: start;
	}

	.table-wrap {
		overflow-x: auto;
	}

	table {
		width: 100%;
		border-collapse: collapse;
		font-size: 0.9rem;
	}

	th {
		text-align: left;
		font-weight: 600;
		color: var(--text-dim);
		font-size: 0.78rem;
		text-transform: uppercase;
		letter-spacing: 0.06em;
		padding: 0.4rem 0.5rem;
		border-bottom: 1px solid var(--line);
	}

	td {
		padding: 0.45rem 0.5rem;
		border-bottom: 1px solid var(--line);
		vertical-align: middle;
	}

	.manual {
		margin-left: 0.4rem;
	}

	.captures {
		display: flex;
		align-items: center;
		gap: 0.3rem;
	}

	.feed ol {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		gap: 0.55rem;
		max-height: 640px;
		overflow-y: auto;
	}

	.feed li {
		display: grid;
		grid-template-columns: 1.5rem 1fr;
		gap: 0 0.4rem;
		font-size: 0.9rem;
	}

	.feed li time {
		grid-column: 2;
	}

	.feed li.capture span:nth-child(2) {
		color: var(--capture);
	}

	.feed li.loss span:nth-child(2) {
		color: var(--loss);
	}

	.feed li.warn span:nth-child(2) {
		color: var(--warn);
	}

	.feed li.win span:nth-child(2) {
		color: var(--win);
	}

	.rules,
	.stats {
		margin-top: 1.5rem;
	}

	.rules summary {
		cursor: pointer;
		font-weight: 600;
	}

	.seed {
		font-size: 0.75rem;
		overflow-wrap: anywhere;
	}

	@media (max-width: 960px) {
		.columns {
			grid-template-columns: minmax(0, 1fr);
		}
	}

	@media (max-width: 480px) {
		.members {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
