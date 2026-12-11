#!/usr/bin/env python3
# -*- coding: UTF-8 -*-
# SPDX-FileCopyrightText: 2026 Ahmed Sami
# SPDX-License-Identifier: GPL-2.0-or-later
"""Test the Mahdar NVDA add-on without Windows or a screen reader.

The add-on is imported the way NVDA loads a global plugin: an empty
``globalPlugins`` package whose search path is the add-on's ``globalPlugins``
folder, with the plugin imported as ``globalPlugins.mahdar``. That catches a
bare import of a sibling module, which makes NVDA load nothing at all.

NVDA's UI, speech and settings modules are stubbed. The tests prove the puzzle
logic, the game flow and the gesture wiring, not that a speaker makes a sound.

Run from the repository root::

    python tools/test_addon.py
"""
from __future__ import annotations

import builtins
import importlib
import json
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addon"

sys.dont_write_bytecode = True

# Gestures NVDA 2026.3 already binds to NVDA+shift+<letter>.
NVDA_DEFAULT_SHIFT_LETTERS = {
	"a", "b", "c", "d", "f", "i", "l", "m",
	"n", "o", "r", "s", "w", "z",
}

SPOKEN: list[str] = []
BROWSED: list[tuple[str, str | None]] = []
GESTURES: dict[str, str] = {}


def _install_stubs() -> None:
	"""Install the minimum of NVDA that the plugin imports."""
	ui = types.ModuleType("ui")

	def browseableMessage(text, title=None, *args, **kwargs):
		BROWSED.append((text, title))

	def message(text, *args, **kwargs):
		SPOKEN.append(text)

	ui.browseableMessage = browseableMessage
	ui.message = message
	sys.modules["ui"] = ui

	scriptHandler = types.ModuleType("scriptHandler")

	def script(description="", gesture=None, **kwargs):
		def decorate(func):
			GESTURES[func.__name__] = gesture or ""
			return func
		return decorate

	scriptHandler.script = script
	scriptHandler._gestures = {}
	sys.modules["scriptHandler"] = scriptHandler

	globalVars = types.ModuleType("globalVars")
	globalVars.appArgs = types.SimpleNamespace(configPath=tempfile.mkdtemp(prefix="mahdar-cfg-"))
	sys.modules["globalVars"] = globalVars

	class GlobalPlugin:
		def __init__(self, *args, **kwargs):
			pass

		def terminate(self):
			pass

	globalPluginHandler = types.ModuleType("globalPluginHandler")
	globalPluginHandler.GlobalPlugin = GlobalPlugin
	sys.modules["globalPluginHandler"] = globalPluginHandler

	log = types.ModuleType("log")
	for level in ("debug", "info", "warning", "error"):
		setattr(log, level, lambda *a, **k: None)
	sys.modules["log"] = log

	addonHandler = types.ModuleType("addonHandler")
	addonHandler.initTranslation = lambda *a, **k: None
	addonHandler.getCodeAddon = lambda: types.SimpleNamespace(name="mahdar")
	sys.modules["addonHandler"] = addonHandler

	if not hasattr(builtins, "_"):
		builtins._ = lambda text, *a, **k: text


def load_plugin():
	"""Import the add-on the way NVDA does and return (module, plugin)."""
	_install_stubs()
	package = types.ModuleType("globalPlugins")
	package.__path__ = [str(ADDON / "globalPlugins")]
	sys.modules["globalPlugins"] = package
	module = importlib.import_module("globalPlugins.mahdar")
	return module, module.GlobalPlugin()


def test_package_layout() -> None:
	manifest = ADDON / "manifest.ini"
	assert manifest.is_file(), "addon/manifest.ini is missing"
	values = {}
	for line in manifest.read_text(encoding="utf-8").splitlines():
		if "=" in line and not line.strip().startswith(("#", ";")):
			key, value = line.split("=", 1)
			values[key.strip()] = value.strip()
	for key in ("name", "summary", "description", "author", "version", "minimumNVDAVersion", "url"):
		assert values.get(key), f"manifest.ini has no {key}"
	assert values["name"] == "mahdar"
	assert values["url"] == "https://github.com/AhmedSamyOfficial/mahdar", "manifest url does not match the repository"
	doc = values.get("docFileName", "readme.html")
	for language in ("ar", "en"):
		assert (ADDON / "doc" / language / doc).is_file(), f"addon/doc/{language}/{doc} is missing"
	for module in ("mahdar.py", "mahdarEngine.py"):
		assert (ADDON / "globalPlugins" / module).is_file(), f"globalPlugins/{module} is missing"


def test_plugin_loads() -> None:
	module, plugin = load_plugin()
	assert plugin.game is not None, "the plugin did not create a game"
	assert len(GESTURES) >= 7, f"expected at least 7 scripts, found {len(GESTURES)}"
	for name, gesture in GESTURES.items():
		if not gesture:
			continue
		assert gesture.startswith("kb:NVDA+shift+"), f"{name} uses {gesture}, not an NVDA+shift gesture"
		letter = gesture.rsplit("+", 1)[-1].lower()
		assert letter not in NVDA_DEFAULT_SHIFT_LETTERS, f"{name} reuses NVDA's own NVDA+shift+{letter}"
	letters = [g.rsplit("+", 1)[-1].lower() for g in GESTURES.values() if g]
	assert len(letters) == len(set(letters)), "two scripts share one gesture"
	plugin.terminate()


def test_cases_are_solvable() -> None:
	_install_stubs()
	package = types.ModuleType("globalPlugins")
	package.__path__ = [str(ADDON / "globalPlugins")]
	sys.modules["globalPlugins"] = package
	engine = importlib.import_module("globalPlugins.mahdarEngine")
	checked = 0
	for level, config in engine.LEVELS.items():
		for seed in range(1, 41):
			case = engine.generate_case(seed, level)
			names = [suspect[0] for suspect in case.suspects]
			places = list(case.world.values())
			assert len(names) == config["suspects"], f"{level} seed {seed}: wrong suspect count"
			assert len(case.statements) == config["statements"] * len(names), f"{level} seed {seed}: wrong statement count"
			solved = engine.possible_culprits(names, places, case.statements)
			assert solved == [case.culprit], f"{level} seed {seed}: solvable by {solved}, expected {case.culprit}"
			for statement in case.statements:
				truth = engine.statement_is_true(statement, case.world)
				expected = statement["speaker"] != case.culprit
				assert truth is expected, f"{level} seed {seed}: a {statement['speaker']} statement is not {expected}"
			for name in names:
				lines = case.lines_by(name)
				assert lines, f"{level} seed {seed}: {name} says nothing"
				assert all(isinstance(line, str) and line.strip() for line in lines)
			checked += 1
	assert checked == 40 * len(engine.LEVELS)


def test_game_flow() -> None:
	_install_stubs()
	package = types.ModuleType("globalPlugins")
	package.__path__ = [str(ADDON / "globalPlugins")]
	sys.modules["globalPlugins"] = package
	engine = importlib.import_module("globalPlugins.mahdarEngine")

	with tempfile.TemporaryDirectory() as folder:
		stats_path = Path(folder) / "stats.json"
		game = engine.MahdarGame(stats_path=stats_path)
		case = game.new_case(seed=7)
		assert case is not None and game.case is case

		innocent = next(name for name in game.suspects if name != case.culprit)
		before = game.attempts_left
		solved, _text = game.accuse(innocent)
		assert not solved, "accusing an innocent person solved the case"
		assert game.attempts_left == before - 1, "a wrong accusation did not cost an attempt"

		game.new_case(seed=11)
		open_before = len(game.open_suspects())
		hint = game.hint()
		assert hint.strip(), "the hint is empty"
		assert len(game.open_suspects()) <= open_before, "the hint did not narrow the suspects"

		case = game.case
		solved, _text = game.accuse(case.culprit)
		assert solved, "accusing the culprit did not solve the case"
		assert game.stats["solved"] >= 1, "a solved case was not recorded"

		game.save_stats()
		reloaded = engine.MahdarGame(stats_path=stats_path)
		assert reloaded.stats["solved"] == game.stats["solved"], "stats did not survive a reload"

		game.cycle_level()
		assert game.level in engine.LEVELS, "cycle_level left an unknown level"


def main() -> int:
	tests = (
		test_package_layout,
		test_plugin_loads,
		test_cases_are_solvable,
		test_game_flow,
	)
	failures = 0
	for test in tests:
		try:
			test()
		except AssertionError as error:
			failures += 1
			print(f"FAIL {test.__name__}: {error}")
		except Exception as error:  # noqa: BLE001
			failures += 1
			print(f"ERROR {test.__name__}: {type(error).__name__}: {error}")
		else:
			print(f"ok   {test.__name__}")
	print(f"\n{len(tests) - failures}/{len(tests)} tests passed")
	return 1 if failures else 0


if __name__ == "__main__":
	sys.exit(main())
