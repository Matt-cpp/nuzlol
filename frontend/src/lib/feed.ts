// Mise en mots des effets du moteur pour le fil d'activité.

import type { Effect, Game, GameType } from '#lib/types.ts';

export const QUEUES: Record<number, string> = {
	400: 'Normale (draft)',
	420: 'Classée Solo/Duo',
	440: 'Classée Flex',
	450: 'ARAM',
	480: 'Swiftplay',
	490: 'Partie rapide',
	1700: 'Arena'
};

export function queueName(id: number | null): string {
	return id === null ? '—' : (QUEUES[id] ?? `File ${id}`);
}

export function gameTypeLabel(type: GameType | null | undefined): string {
	return type === 'capture' ? 'Capture' : 'Classique';
}

const REASONS: Record<string, string> = {
	remake: 'remake',
	queue_not_counted: 'file non comptée',
	champion_not_alive: 'champion hors roster ou mort',
	run_inactive: 'run inactive',
	no_starter: 'starter non choisi',
	member_eliminated: 'joueur éliminé',
	match_not_found: 'match introuvable',
	timeout: 'délai dépassé'
};

export function reasonLabel(reason: string | null): string {
	return reason ? (REASONS[reason] ?? reason) : '';
}

export function gameOutcome(game: Pick<Game, 'status' | 'win' | 'reason'>): {
	label: string;
	tone: 'win' | 'loss' | 'neutral';
} {
	if (game.status === 'valid') {
		return game.win ? { label: 'Victoire', tone: 'win' } : { label: 'Défaite', tone: 'loss' };
	}
	const prefix = { invalid: 'Invalide', ignored: 'Ignorée', cancelled: 'Annulée' }[game.status];
	return { label: `${prefix} (${reasonLabel(game.reason)})`, tone: 'neutral' };
}

export interface FeedLine {
	key: string;
	when: string;
	icon: string;
	text: string;
	champion?: number;
	tone?: 'win' | 'loss' | 'capture' | 'warn';
}

type Names = (memberId: string) => string;
type ChampionName = (key: number) => string;

/** Lignes lisibles du fil d'activité ; les effets techniques (tirages, compteur) sont omis. */
export function describe(effect: Effect, names: Names, champ: ChampionName): FeedLine | null {
	const p: Record<string, unknown> = effect.payload;
	const who = typeof p.member_id === 'string' ? names(p.member_id) : '';
	const base = { key: `${effect.event_seq}-${effect.idx}`, when: effect.occurred_at };
	const c = typeof p.champion === 'number' ? p.champion : undefined;
	switch (effect.type) {
		case 'run_activated':
			return { ...base, icon: '🚩', text: 'La run commence !' };
		case 'member_added':
			return { ...base, icon: '👋', text: `${who} rejoint la run` };
		case 'champion_acquired': {
			const how = { starter: 'choisit son starter', drop: 'capture (drop)', wheel: 'capture (roue)' }[
				p.source as 'starter' | 'drop' | 'wheel'
			];
			return { ...base, icon: p.source === 'starter' ? '⭐' : '✨', text: `${who} ${how} : ${champ(c ?? 0)}`, champion: c, tone: 'capture' };
		}
		case 'champion_died':
			return {
				...base,
				icon: '💀',
				text: `${champ(c ?? 0)} meurt (${p.reason === 'penalty' ? 'pénalité' : 'défaite'}) — ${who}`,
				champion: c,
				tone: 'loss'
			};
		case 'game_type_determined':
			return p.live
				? { ...base, icon: '🎮', text: `${who} entre en partie ${p.game_type === 'capture' ? 'de capture' : 'classique'} avec ${champ(c ?? 0)}`, champion: c }
				: null;
		case 'off_roster_warning':
			return { ...base, icon: '⚠️', text: `${who} joue ${champ(c ?? 0)}, qui n'est pas dans son roster vivant !`, champion: c, tone: 'warn' };
		case 'game_recorded': {
			const outcome = gameOutcome({ status: p.status as Game['status'], win: p.win as boolean | null, reason: p.reason as string | null });
			if (p.status === 'ignored' && p.reason === 'queue_not_counted') return null;
			return { ...base, icon: '📜', text: `${who} : ${outcome.label}${c ? ` avec ${champ(c)}` : ''}`, champion: c, tone: outcome.tone === 'neutral' ? undefined : outcome.tone };
		}
		case 'wheel_spun':
			return { ...base, icon: '🎡', text: `La roue de ${who} tourne parmi ${(p.candidates as number[]).length} champion(s)`, tone: 'capture' };
		case 'wheel_skipped':
			return { ...base, icon: '🎡', text: `Pas de roue pour ${who} : ${p.reason === 'no_kills' ? 'aucun kill' : 'aucun champion capturable'}` };
		case 'captures_cancelled':
			return { ...base, icon: '🚫', text: `Captures de ${who} annulées (défaite)`, tone: 'warn' };
		case 'penalty_applied':
			return { ...base, icon: '⚖️', text: `Pénalité pour ${who}`, tone: 'warn' };
		case 'member_eliminated':
			return { ...base, icon: '☠️', text: `${who} n'a plus aucun champion vivant`, tone: 'loss' };
		case 'run_ended':
			return { ...base, icon: '🏁', text: 'Fin de la run', tone: 'loss' };
		default:
			return null;
	}
}
