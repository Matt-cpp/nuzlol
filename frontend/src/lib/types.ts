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
	/** Début de la pause en cours : les parties commencées pendant la pause ne comptent pas. */
	paused_since: string | null;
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

export interface SyncResult {
	accounts: number;
	in_game: number;
	processed: number;
	waiting: number;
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

export interface RulesetRecord {
	id: string;
	name: string;
	parent_id: string | null;
	schema_version: number;
	config: RulesetConfig;
	created_at: string;
	updated_at: string;
}

export type RulesetConfig = Record<string, unknown> & { name: string; description?: string };

export interface ChampionStats {
	champion: number;
	status: 'alive' | 'dead';
	source: 'starter' | 'drop' | 'wheel';
	acquired_at: string;
	died_at: string | null;
	games: number;
	wins: number;
	losses: number;
	kills: number;
	captures: number;
	lifetime_games: number;
}

export interface MemberStats {
	member_id: string;
	games: number;
	wins: number;
	losses: number;
	kills: number;
	captures: number;
	deaths: number;
	champions: ChampionStats[];
}

export interface RunRecord {
	run_id: string;
	name: string;
	kind: RunKind;
	status: RunStatus;
	started_at: string | null;
	ended_at: string | null;
	previous_run_id: string | null;
	games: number;
	wins: number;
	captures: number;
	deaths: number;
}

export interface Records {
	runs: RunRecord[];
	champions: { champion: number; games: number; wins: number; kills: number }[];
	longest_run: string | null;
	most_captures: string | null;
}

export interface RunEvent {
	seq: number;
	type: string;
	payload: Record<string, unknown> | null;
	original_payload: Record<string, unknown>;
	corrected: boolean;
	actor_user_id: string | null;
	reason: string | null;
	occurred_at: string;
}

export interface CorrectionPreview {
	target_seq: number;
	status_before: RunStatus;
	status_after: RunStatus;
	has_changes: boolean;
	members: {
		member_id: string;
		alive_before: number[];
		alive_after: number[];
		dead_before: number[];
		dead_after: number[];
		eliminated_before: boolean;
		eliminated_after: boolean;
	}[];
	skipped: { seq: number; type: string; code: string; message: string }[];
}

/** Sous-ensemble du JSON Schema produit par pydantic pour le ruleset. */
export interface JsonSchema {
	type?: string;
	title?: string;
	description?: string;
	enum?: (string | number)[];
	minimum?: number;
	maximum?: number;
	anyOf?: JsonSchema[];
	items?: JsonSchema;
	properties?: Record<string, JsonSchema>;
	$ref?: string;
	$defs?: Record<string, JsonSchema>;
}
