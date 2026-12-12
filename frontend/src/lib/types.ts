// Types des réponses de l'API (miroir de backend/src/nuzlol/api/schemas.py).

export type RunKind = 'solo' | 'team';
export type RunStatus = 'lobby' | 'active' | 'finished';
export type MemberRole = 'owner' | 'member';
export type GameType = 'classic' | 'capture';

export interface User {
	id: string;
	display_name: string;
	avatar_url: string | null;
	active_run_id: string | null;
	unowned_champions: number[];
}

export interface RiotAccount {
	id: string;
	puuid: string;
	game_name: string;
	tag_line: string;
	platform: string;
	profile_icon_id: number | null;
	summoner_level: number | null;
	verified_at: string;
}

export interface RunSummary {
	id: string;
	name: string;
	kind: RunKind;
	status: RunStatus;
	role: MemberRole;
	member_count: number;
	created_at: string;
	ended_at: string | null;
	is_active: boolean;
}

export interface Me {
	user: User;
	riot_accounts: RiotAccount[];
	runs: RunSummary[];
}

export interface PendingGame {
	match_id: string;
	ordinal: number;
	game_type: GameType;
	champion: number;
	live: boolean;
}

export interface NextGame {
	ordinal: number;
	game_type: GameType;
	games_until_capture: number;
	current: PendingGame | null;
}

export interface Member {
	user_id: string;
	display_name: string;
	avatar_url: string | null;
	role: MemberRole;
	eliminated: boolean;
	in_game: boolean;
	alive: number[];
	dead: number[];
	starter_offer: number[] | null;
	current_game: PendingGame | null;
	next_game: NextGame | null;
}

export interface RunView {
	id: string;
	name: string;
	kind: RunKind;
	status: RunStatus;
	my_role: MemberRole;
	created_at: string;
	started_at: string | null;
	ended_at: string | null;
	end_reason: string | null;
	seed_commitment: string;
	seed: string | null;
	previous_run_id: string | null;
	ruleset: Record<string, Record<string, unknown>> & { name: string };
	members: Member[];
}

export interface Game {
	match_id: string;
	member_user_id: string;
	event_seq: number;
	status: 'valid' | 'invalid' | 'ignored' | 'cancelled';
	reason: string | null;
	champion_key: number | null;
	queue_id: number | null;
	win: boolean | null;
	game_type: GameType | null;
	ordinal: number | null;
	live: boolean | null;
	kills: Record<string, number>;
	captured: number[];
	manual: boolean;
	occurred_at: string;
}

export interface Effect {
	event_seq: number;
	idx: number;
	type: string;
	payload: Record<string, unknown> & { type: string };
	occurred_at: string;
}

export interface Champion {
	key: number;
	slug: string;
	name: string;
	image: string;
	ddragon_version: string;
}

export interface Verification {
	id: string;
	game_name: string;
	tag_line: string;
	expected_icon_id: number;
	expires_at: string;
}

export interface InviteCreated {
	id: string;
	code: string;
	max_uses: number | null;
	uses: number;
	expires_at: string | null;
}

export interface InvitePreview {
	run_id: string;
	run_name: string;
	kind: RunKind;
	status: RunStatus;
	member_count: number;
}

export interface AuthConfig {
	discord: boolean;
	dev_login: boolean;
}

export interface WheelSpin {
	member_id: string;
	match_id: string;
	candidates: number[];
	weights: number[];
	result: number;
}
