# -*- coding: UTF-8 -*-
# SPDX-FileCopyrightText: 2026 Ahmed Sami
# SPDX-License-Identifier: GPL-2.0-or-later
"""Deduction engine for Mahdar, an audio and text mystery game.

A case is a small logic puzzle generated from rules, never from stored
content: a group of people were each in a different room, exactly one of them
is the culprit, and the culprit is the only one whose statements are false.
The engine generates a case and then proves, by exhaustive search, that the
statements leave exactly one possible culprit. A case that does not pass that
proof is thrown away, so the player is never asked to guess.

Nothing here touches the network, the filesystem outside its own statistics
file, or NVDA's user interface.
"""
from __future__ import annotations

import json
import random
from itertools import permutations
from pathlib import Path

import addonHandler
import log

addonHandler.initTranslation()

# name, gender, job. The gender only drives the Arabic verb agreement.
SUSPECTS = (
	("سليم", "m", "الطبيب"),
	("هدى", "f", "الطبيبة"),
	("كريم", "m", "النجار"),
	("نور", "f", "المعلمة"),
	("فؤاد", "m", "المحاسب"),
	("ليلى", "f", "الصيدلانية"),
	("مروان", "m", "المزارع"),
	("سلمى", "f", "الخبازة"),
)

PLACES = ("المطبخ", "الحديقة", "المكتب", "المرآب", "السطح", "القبو", "المخزن", "الشرفة")

LEVELS = {
	"easy": {"suspects": 3, "places": 4, "statements": 2, "attempts": 3},
	"medium": {"suspects": 4, "places": 5, "statements": 2, "attempts": 3},
	"hard": {"suspects": 5, "places": 6, "statements": 3, "attempts": 2},
	"expert": {"suspects": 5, "places": 7, "statements": 3, "attempts": 2},
	"master": {"suspects": 6, "places": 8, "statements": 3, "attempts": 2},
}

LEVEL_ORDER = ("easy", "medium", "hard", "expert", "master")

STATS_SCHEMA = 1
DEFAULT_STATS = {
	"schema": STATS_SCHEMA,
	"solved": 0,
	"failed": 0,
	"streak": 0,
	"best_streak": 0,
	"hints": 0,
}


def attempts_phrase(count: int) -> str:
	"""Return the Arabic wording for a small number of attempts."""
	if count == 1:
		# Translators: one attempt left.
		return _("محاولة واحدة")
	if count == 2:
		# Translators: two attempts left.
		return _("محاولتان")
	if 3 <= count <= 10:
		# Translators: three to ten attempts left. {count} is the number.
		return _("{count} محاولات").format(count=count)
	# Translators: eleven or more attempts left. {count} is the number.
	return _("{count} محاولة").format(count=count)


def level_label(level: str) -> str:
	labels = {
		# Translators: difficulty level name.
		"easy": _("سهل"),
		# Translators: difficulty level name.
		"medium": _("متوسط"),
		# Translators: difficulty level name.
		"hard": _("صعب"),
		# Translators: difficulty level name.
		"expert": _("خبير"),
		# Translators: difficulty level name.
		"master": _("محترف"),
	}
	return labels.get(level, level)


def _place_sentence(speaker: str, place: str) -> str:
	# Translators: a suspect says where they were. {place} is a room name.
	return _("كنت في {place}.").format(place=place)


def _place_not_sentence(place: str) -> str:
	# Translators: a suspect denies being in a room. {place} is a room name.
	return _("لم أكن في {place}.").format(place=place)


def _other_sentence(other: str, gender: str, place: str) -> str:
	verb = _("كان") if gender == "m" else _("كانت")
	# Translators: a suspect says where another person was. {other} is a name, {verb} agrees with that person's gender, {place} is a room name.
	return _("{other} {verb} في {place}.").format(other=other, verb=verb, place=place)


def _other_not_sentence(other: str, gender: str, place: str) -> str:
	verb = _("لم يكن") if gender == "m" else _("لم تكن")
	# Translators: a suspect says another person was not in a room. {other} is a name, {verb} agrees with that person's gender, {place} is a room name.
	return _("{other} {verb} في {place}.").format(other=other, verb=verb, place=place)


def _nobody_sentence(place: str) -> str:
	# Translators: a suspect says a room was empty. {place} is a room name.
	return _("لم يكن أحد في {place}.").format(place=place)


def statement_is_true(statement: dict, world: dict[str, str]) -> bool:
	"""Return whether ``statement`` holds in the given assignment of people to rooms."""
	kind = statement["kind"]
	params = statement["params"]
	if kind == "in":
		return world[params["who"]] == params["place"]
	if kind == "not_in":
		return world[params["who"]] != params["place"]
	if kind == "nobody":
		return params["place"] not in world.values()
	raise ValueError(f"unknown statement kind: {kind}")


def _statement_candidates(speaker: str, subject: str | None, world: dict, want_true: bool) -> list[tuple]:
	"""List (kind, who, place) statements that are true, or false, in ``world``.

	``subject`` is the person the statement is about; ``None`` means the
	statement claims that a room was empty.
	"""
	occupied = sorted(set(world.values()))
	empty_places = [place for place in PLACES if place not in occupied]
	candidates: list[tuple] = []
	if subject is None:
		for place in empty_places if want_true else occupied:
			candidates.append(("nobody", None, place))
		return candidates
	if subject == speaker:
		if want_true:
			candidates.append(("in", subject, world[subject]))
			for place in empty_places:
				candidates.append(("not_in", subject, place))
		else:
			for place in PLACES:
				if place != world[subject]:
					candidates.append(("in", subject, place))
			candidates.append(("not_in", subject, world[subject]))
		return candidates
	if want_true:
		candidates.append(("in", subject, world[subject]))
		for place in empty_places:
			candidates.append(("not_in", subject, place))
	else:
		for place in PLACES:
			if place != world[subject]:
				candidates.append(("in", subject, place))
		candidates.append(("not_in", subject, world[subject]))
	return candidates


def _make_statements(rng, speaker: str, others: list[str], world: dict, count: int, want_true: bool, used: set) -> list[dict]:
	"""Build ``count`` statements by ``speaker``, each about a different person.

	Keeping the subjects distinct stops one suspect from making two claims
	that cancel each other out, which used to hand the answer to the player.
	"""
	subjects: list[str | None] = [speaker]
	pool = list(others)
	rng.shuffle(pool)
	subjects.extend(pool)
	if count > len(subjects):
		subjects.extend([None] * (count - len(subjects)))
	elif count >= 3 and rng.random() < 0.5:
		# Claiming a room was empty is a different kind of clue, so it shows
		# up on the levels that give each suspect three statements.
		subjects[count - 1] = None
	statements: list[dict] = []
	for subject in subjects[:count]:
		candidates = [
			candidate for candidate in _statement_candidates(speaker, subject, world, want_true)
			if candidate not in used
		]
		if not candidates:
			continue
		# "X was in Y" is easier to follow by ear than a pile of negations,
		# so positive claims are drawn more often.
		candidates = candidates + [candidate for candidate in candidates if candidate[0] == "in"] * 2
		kind, who, place = rng.choice(candidates)
		used.add((kind, who, place))
		params = {"place": place}
		if who is not None:
			params["who"] = who
		statements.append({"speaker": speaker, "kind": kind, "params": params})
	return statements


def render_statement(statement: dict, suspects_by_name: dict) -> str:
	speaker = statement["speaker"]
	kind = statement["kind"]
	params = statement["params"]
	if kind == "in" and params["who"] == speaker:
		return _place_sentence(speaker, params["place"])
	if kind == "in":
		other = params["who"]
		return _other_sentence(other, suspects_by_name[other][1], params["place"])
	if kind == "not_in" and params["who"] == speaker:
		return _place_not_sentence(params["place"])
	if kind == "not_in":
		other = params["who"]
		return _other_not_sentence(other, suspects_by_name[other][1], params["place"])
	return _nobody_sentence(params["place"])


def possible_culprits(names: list[str], places: list[str], statements: list[dict]) -> list[str]:
	"""Return every suspect who could be the culprit without contradiction.

	The culprit is the only person whose statements are all false, so a
	candidate survives when at least one arrangement of people in rooms makes
	their statements false and everybody else's true.
	"""
	found = []
	for candidate in names:
		for arrangement in permutations(places, len(names)):
			world = dict(zip(names, arrangement))
			if all(
				statement_is_true(statement, world) == (statement["speaker"] != candidate)
				for statement in statements
			):
				found.append(candidate)
				break
	return found


class Case:
	"""One generated case, ready to play."""

	def __init__(self, seed: int, level: str, suspects: tuple, world: dict, culprit: str, statements: list[dict]):
		self.seed = seed
		self.level = level
		self.suspects = suspects
		self.world = world
		self.culprit = culprit
		self.statements = statements
		self.suspects_by_name = {suspect[0]: suspect for suspect in suspects}

	def signature(self) -> str:
		"""A short fingerprint of the puzzle, used to avoid repeats."""
		parts = sorted(
			f"{statement['speaker']}|{statement['kind']}|{statement['params'].get('who')}|{statement['params']['place']}"
			for statement in self.statements
		)
		return "|".join(parts) + f"|{self.culprit}"

	def statements_by(self, name: str) -> list[dict]:
		return [statement for statement in self.statements if statement["speaker"] == name]

	def lines_by(self, name: str) -> list[str]:
		return [render_statement(statement, self.suspects_by_name) for statement in self.statements_by(name)]

	def suspects_text(self) -> str:
		# Translators: {name} is a person's name, {job} their job.
		return "، ".join(_("{name} ({job})").format(name=name, job=job) for name, _gender, job in self.suspects)


def generate_case(seed: int, level: str = "medium") -> Case:
	"""Build a case that is provably solvable from its own statements."""
	config = LEVELS.get(level, LEVELS["medium"])
	rng = random.Random(seed)
	for _attempt in range(1500):
		suspects = tuple(rng.sample(SUSPECTS, config["suspects"]))
		names = [suspect[0] for suspect in suspects]
		places = rng.sample(PLACES, config["places"])
		world = dict(zip(names, places))
		culprit = rng.choice(names)
		used: set = set()
		statements: list[dict] = []
		for name in names:
			others = [other for other in names if other != name]
			statements.extend(_make_statements(
				rng, name, others, world, config["statements"], want_true=(name != culprit), used=used,
			))
		if len(statements) != config["statements"] * len(names):
			continue
		if possible_culprits(names, places, statements) == [culprit]:
			return Case(seed, level, suspects, world, culprit, statements)
	raise RuntimeError("could not generate a solvable case")


class MahdarGame:
	"""Game state: the current case, the attempts left and the player's record."""

	def __init__(self, stats_path: Path):
		self.stats_path = Path(stats_path)
		self.stats = self._load_stats()
		self.level = "medium"
		self.case: Case | None = None
		self.attempts_left = LEVELS[self.level]["attempts"]
		self.eliminated: list[str] = []
		self.hints_used = 0
		self.finished = False
		self.recent_signatures: list[str] = []
		self._seed_counter = random.SystemRandom().randrange(1, 10 ** 6)

	# ------------------------------------------------------------------ stats

	def _load_stats(self) -> dict:
		try:
			raw = json.loads(self.stats_path.read_text(encoding="utf-8"))
		except (OSError, ValueError):
			return dict(DEFAULT_STATS)
		stats = dict(DEFAULT_STATS)
		if not isinstance(raw, dict):
			return stats
		if raw.get("schema") != STATS_SCHEMA:
			return stats
		for key in ("solved", "failed", "streak", "best_streak", "hints"):
			value = raw.get(key)
			if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
				stats[key] = value
		return stats

	def save_stats(self) -> None:
		try:
			self.stats_path.parent.mkdir(parents=True, exist_ok=True)
			temporary = self.stats_path.with_suffix(".tmp")
			temporary.write_text(json.dumps(self.stats, ensure_ascii=False, indent=2), encoding="utf-8")
			temporary.replace(self.stats_path)
		except OSError as error:
			log.error(f"Mahdar: cannot write the statistics file {self.stats_path}: {error}")

	# ------------------------------------------------------------------ cases

	def next_seed(self) -> int:
		self._seed_counter += 1
		return self._seed_counter

	def new_case(self, seed: int | None = None) -> Case:
		"""Open a case that has not already been played recently."""
		seed = self.next_seed() if seed is None else seed
		case = generate_case(seed, self.level)
		attempts = 0
		while case.signature() in self.recent_signatures and attempts < 25:
			seed = self.next_seed()
			case = generate_case(seed, self.level)
			attempts += 1
		self.recent_signatures.append(case.signature())
		self.recent_signatures = self.recent_signatures[-50:]
		self.case = case
		self.attempts_left = LEVELS[self.level]["attempts"]
		self.eliminated = []
		self.hints_used = 0
		self.finished = False
		return self.case

	def set_level(self, level: str) -> str:
		if level not in LEVELS:
			return level_label(self.level)
		self.level = level
		return level_label(level)

	def cycle_level(self) -> str:
		index = (LEVEL_ORDER.index(self.level) + 1) % len(LEVEL_ORDER)
		return self.set_level(LEVEL_ORDER[index])

	@property
	def suspects(self) -> list[str]:
		if self.case is None:
			return []
		return [suspect[0] for suspect in self.case.suspects]

	def open_suspects(self) -> list[str]:
		return [name for name in self.suspects if name not in self.eliminated]

	def accuse(self, name: str) -> tuple[bool, str]:
		"""Accuse ``name``. Returns whether the case is closed and the message."""
		if self.case is None:
			# Translators: shown when the player acts before a case was generated.
			return False, _("لا توجد قضية مفتوحة. ابدأ قضية جديدة.")
		if self.finished:
			# Translators: shown when the player keeps accusing after the case ended.
			return True, _("القضية اتقفلت. ابدأ قضية جديدة.")
		if name not in self.suspects:
			# Translators: shown when the accused name is not part of the case.
			return False, _("الاسم ده مش من متهمي القضية.")
		if name in self.eliminated:
			# Translators: {name} is a person's name already ruled out by a hint.
			return False, _("الاسم ده مستبعد بتلميح. جرّب غيره.").format(name=name)
		if name == self.case.culprit:
			self.finished = True
			self.stats["solved"] += 1
			self.stats["streak"] += 1
			self.stats["best_streak"] = max(self.stats["best_streak"], self.stats["streak"])
			self.stats["hints"] += self.hints_used
			self.save_stats()
			# Translators: {name} is the culprit, {score} the number of solved cases, {streak} the current streak.
			return True, _("صح. الجاني: {name}. حلّيت {score} قضية، والتتابع {streak}.").format(
				name=name, score=self.stats["solved"], streak=self.stats["streak"],
			)
		self.attempts_left -= 1
		if self.attempts_left <= 0:
			self.finished = True
			self.stats["failed"] += 1
			self.stats["streak"] = 0
			self.stats["hints"] += self.hints_used
			self.save_stats()
			# Translators: {name} is the real culprit.
			return True, _("غلط، ومحاولاتك خلصت. الجاني: {name}.").format(name=self.case.culprit)
		# Translators: {name} is the accused name, {attempts} the remaining attempts wording.
		return False, _("غلط. {name} مش الجاني. باقي لك {attempts}.").format(
			name=name, attempts=attempts_phrase(self.attempts_left),
		)

	def hint(self) -> str:
		"""Rule out one innocent suspect the player has not eliminated yet."""
		if self.case is None:
			# Translators: shown when the player asks for a hint before a case exists.
			return _("لا توجد قضية مفتوحة. ابدأ قضية جديدة.")
		if self.finished:
			# Translators: shown when the player asks for a hint after the case ended.
			return _("القضية اتقفلت. ابدأ قضية جديدة.")
		candidates = [
			name for name in self.open_suspects()
			if name != self.case.culprit
		]
		if not candidates:
			# Translators: shown when every innocent suspect is already ruled out.
			return _("مفيش تلميح إضافي. المتهمون الباقيون واحد منهم الجاني.")
		name = candidates[0]
		self.eliminated.append(name)
		self.hints_used += 1
		# Translators: {name} is a person's name ruled out by the hint.
		return _("تلميح: استبعدنا {name} من قائمة المتهمين.").format(name=name)

	def case_text(self) -> str:
		"""Return the full case description the player can browse."""
		if self.case is None:
			# Translators: shown when there is no open case.
			return _("لا توجد قضية مفتوحة. اضغط NVDA+Shift+P لبدء قضية.")
		lines = []
		# Translators: {seed} is the case number, {level} the difficulty name, {count} the number of suspects.
		lines.append(_("قضية رقم {seed}، مستوى {level}، {count} متهمين.").format(
			seed=self.case.seed, level=level_label(self.level), count=len(self.suspects),
		))
		# Translators: {suspects} is the list of suspects with their jobs.
		lines.append(_("المتهمون: {suspects}").format(suspects=self.case.suspects_text()))
		lines.append(_("كل واحد فيهم كان في مكان مختلف. واحد بس منهم هو الجاني، وكل كلامه كذب، والباقي كلامهم صدق."))
		lines.append("")
		for name in self.suspects:
			state = _(" (مستبعد)") if name in self.eliminated else ""
			# Translators: {name} is a person's name, {state} marks a ruled out suspect.
			lines.append(_("{name}{state}:").format(name=name, state=state))
			for line in self.case.lines_by(name):
				lines.append(f"  {line}")
		lines.append("")
		if self.finished:
			# Translators: shown when the case is over.
			lines.append(_("القضية اتقفلت. ابدأ قضية جديدة."))
		else:
			# Translators: {attempts} is the remaining attempts wording.
			lines.append(_("باقي لك {attempts}.").format(attempts=attempts_phrase(self.attempts_left)))
		# Translators: {solved} is the number of solved cases, {streak} the current streak, {best} the best streak.
		lines.append(_("سجلّك: {solved} قضية محلولة، تتابع {streak}، وأفضل تتابع {best}.").format(
			solved=self.stats["solved"], streak=self.stats["streak"], best=self.stats["best_streak"],
		))
		# Translators: {seed} is the case number the player can share or replay.
		lines.append(_("رقم القضية: {seed}").format(seed=self.case.seed))
		return "\n".join(lines)
