<script lang="ts">
	import ChampionIcon from '#lib/components/ChampionIcon.svelte';
	import { gameTypeLabel } from '#lib/feed.ts';
	import type { Member, RunStatus } from '#lib/types.ts';

	let { member, runStatus, isMe }: { member: Member; runStatus: RunStatus; isMe: boolean } = $props();

	const next = $derived(member.next_game);
	const current = $derived(member.current_game);
</script>

<article class="member" class:eliminated={member.eliminated}>
	<header>
		{#if member.avatar_url}
			<img class="avatar" src={member.avatar_url} alt="" width="40" height="40" />
		{:else}
			<span class="avatar placeholder" aria-hidden="true">{member.display_name.slice(0, 1)}</span>
		{/if}
		<div class="who">
			<h3>
				{member.display_name}
				{#if isMe}<span class="me">(toi)</span>{/if}
			</h3>
			<div class="meta-line">
				{#if member.eliminated}
					<span class="status danger">Éliminé</span>
				{:else if member.paused_since}
					<span class="status warning">En pause</span>
				{:else if member.in_game}
					<span class="status success">En partie</span>
				{:else}
					<span class="status hollow">Pas en partie</span>
				{/if}
				{#if member.role === 'owner'}<span>Owner</span>{/if}
			</div>
		</div>
	</header>

	{#if runStatus === 'active' && !member.eliminated}
		<section class="next" aria-label="Prochaine partie">
			{#if current && member.in_game}
				<div class="line">
					<span class="muted">Partie en cours</span>
					<span class:tone-capture={current.game_type === 'capture'}>{gameTypeLabel(current.game_type)}</span>
				</div>
			{/if}
			{#if next}
				<div class="line">
					<span class="muted">Prochaine partie</span>
					<span class:tone-capture={next.game_type === 'capture'}>{gameTypeLabel(next.game_type)}</span>
				</div>
				<p class="countdown">
					{#if next.games_until_capture === 0}
						La prochaine partie est une <strong class="tone-capture">capture</strong>.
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
		<h4>Roster <span class="count">{member.alive.length}</span></h4>
		{#if member.alive.length}
			<div class="icons">
				{#each member.alive as key (key)}
					<ChampionIcon {key} size={44} label />
				{/each}
			</div>
		{:else}
			<p class="muted secondary">Aucun champion vivant.</p>
		{/if}
	</section>

	{#if member.dead.length}
		<section aria-label="Cimetière">
			<h4>Cimetière <span class="count">{member.dead.length}</span></h4>
			<div class="icons dead">
				{#each member.dead as key (key)}
					<ChampionIcon {key} size={32} dead />
				{/each}
			</div>
		</section>
	{/if}
</article>

<style>
	.member {
		display: flex;
		flex-direction: column;
		gap: var(--space-6);
		padding: var(--space-6);
		background: var(--surface-1);
		border: 1px solid var(--border-1);
		border-radius: var(--radius);
		box-shadow: var(--edge);
	}

	.eliminated {
		opacity: 0.7;
	}

	header {
		display: flex;
		align-items: center;
		gap: var(--space-3);
	}

	.avatar {
		width: 40px;
		height: 40px;
		border-radius: 50%;
		flex: none;
	}

	.placeholder {
		display: grid;
		place-items: center;
		background: var(--surface-2);
		border: 1px solid var(--border-2);
		font-weight: var(--weight-semibold);
	}

	.who {
		display: flex;
		flex-direction: column;
		gap: var(--space-1);
	}

	h3 {
		font-size: var(--text-body);
	}

	.me {
		color: var(--fg-3);
		font-weight: var(--weight-regular);
	}

	.next {
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
		padding: var(--space-3) var(--space-4);
		background: var(--surface-sunken);
		border: 1px solid var(--border-1);
		border-radius: var(--radius-small);
		font-size: var(--text-secondary);
	}

	.line {
		display: flex;
		justify-content: space-between;
		align-items: baseline;
		gap: var(--space-2);
	}

	.countdown {
		padding-top: var(--space-2);
		border-top: 1px solid var(--border-1);
	}

	h4 {
		display: flex;
		align-items: baseline;
		gap: var(--space-2);
		margin-bottom: var(--space-3);
		font-size: var(--text-secondary);
		font-weight: var(--weight-medium);
		color: var(--fg-2);
	}

	.count {
		color: var(--fg-3);
		font-variant-numeric: tabular-nums;
	}

	.icons {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-3) var(--space-4);
	}

	.icons.dead {
		gap: var(--space-2);
	}
</style>
