<script lang="ts">
	import ChampionIcon from '#lib/components/ChampionIcon.svelte';
	import { gameTypeLabel } from '#lib/feed.ts';
	import type { Member, RunStatus } from '#lib/types.ts';

	let { member, runStatus, isMe }: { member: Member; runStatus: RunStatus; isMe: boolean } = $props();

	const next = $derived(member.next_game);
	const current = $derived(member.current_game);
</script>

<article class="card member" class:eliminated={member.eliminated}>
	<header class="row">
		{#if member.avatar_url}
			<img class="avatar" src={member.avatar_url} alt="" width="40" height="40" />
		{:else}
			<span class="avatar placeholder" aria-hidden="true">{member.display_name.slice(0, 1)}</span>
		{/if}
		<div class="who">
			<h3>
				{member.display_name}
				{#if isMe}<span class="faint">(toi)</span>{/if}
			</h3>
			<div class="row status">
				{#if member.eliminated}
					<span class="badge loss">Éliminé</span>
				{:else if member.in_game}
					<span class="badge live"><span class="dot"></span>En partie</span>
				{:else}
					<span class="badge">Pas en partie</span>
				{/if}
				{#if member.role === 'owner'}<span class="badge gold">Owner</span>{/if}
			</div>
		</div>
	</header>

	{#if runStatus === 'active' && !member.eliminated}
		<section class="next" aria-label="Prochaine partie">
			{#if current && member.in_game}
				<div class="line">
					<span class="faint">Partie en cours</span>
					<span class="badge" class:capture={current.game_type === 'capture'}>
						{gameTypeLabel(current.game_type)}
					</span>
				</div>
			{/if}
			{#if next}
				<div class="line">
					<span class="faint">Prochaine partie</span>
					<span class="badge" class:capture={next.game_type === 'capture'}>
						{gameTypeLabel(next.game_type)}
					</span>
				</div>
				<p class="countdown">
					{#if next.games_until_capture === 0}
						La prochaine partie est une <strong>capture</strong>.
					{:else}
						Encore <strong>{next.games_until_capture}</strong>
						partie{next.games_until_capture > 1 ? 's' : ''} classique{next.games_until_capture > 1 ? 's' : ''}
						avant la capture (partie n°{next.ordinal + next.games_until_capture}).
					{/if}
				</p>
			{:else if member.starter_offer}
				<p class="countdown">Choix du starter en attente…</p>
			{/if}
		</section>
	{/if}

	<section aria-label="Roster vivant">
		<h4>Roster <span class="faint">({member.alive.length})</span></h4>
		{#if member.alive.length}
			<div class="icons">
				{#each member.alive as key (key)}
					<ChampionIcon {key} size={46} label />
				{/each}
			</div>
		{:else}
			<p class="faint">Aucun champion vivant.</p>
		{/if}
	</section>

	{#if member.dead.length}
		<section aria-label="Cimetière">
			<h4>Cimetière <span class="faint">({member.dead.length})</span></h4>
			<div class="icons">
				{#each member.dead as key (key)}
					<ChampionIcon {key} size={34} dead />
				{/each}
			</div>
		</section>
	{/if}
</article>

<style>
	.member {
		display: flex;
		flex-direction: column;
		gap: 0.9rem;
	}

	.eliminated {
		opacity: 0.75;
	}

	.avatar {
		border-radius: 50%;
		width: 40px;
		height: 40px;
	}

	.placeholder {
		display: grid;
		place-items: center;
		background: var(--line);
		font-weight: 700;
	}

	.who h3 {
		margin: 0;
	}

	.status {
		gap: 0.4rem;
		margin-top: 0.2rem;
	}

	.badge.live {
		color: var(--win);
		border-color: rgb(89 199 122 / 0.5);
	}

	.dot {
		width: 7px;
		height: 7px;
		border-radius: 50%;
		background: var(--win);
		animation: pulse 1.4s infinite;
	}

	@keyframes pulse {
		50% {
			opacity: 0.3;
		}
	}

	.next {
		background: var(--bg-sunken);
		border: 1px solid var(--line);
		border-radius: var(--radius-small);
		padding: 0.7rem 0.8rem;
	}

	.line {
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 0.5rem;
	}

	.countdown {
		margin: 0.4rem 0 0;
		font-size: 0.9rem;
	}

	h4 {
		margin: 0 0 0.45rem;
		font-size: 0.85rem;
		text-transform: uppercase;
		letter-spacing: 0.08em;
		color: var(--text-dim);
	}

	.icons {
		display: flex;
		flex-wrap: wrap;
		gap: 0.6rem 1rem;
	}
</style>
