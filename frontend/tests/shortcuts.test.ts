import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createDefaultShortcutPreferences,
  formatKeyboardEventCombo,
  isEditableTarget,
  loadLocalShortcutPreferences,
  normalizeKeyCombo,
  saveLocalShortcutPreferences,
  validateShortcutConfig,
} from '../src/lib/shortcuts.ts';

test('default shortcuts validate cleanly without conflicts', () => {
  const prefs = createDefaultShortcutPreferences();
  const res = validateShortcutConfig(prefs);
  assert.equal(res.valid, true);
  assert.deepEqual(res.errors, []);
});

test('collision and reserved browser keys are rejected', () => {
  const prefs = createDefaultShortcutPreferences();
  prefs.actions.exclude = 'i';
  const dupRes = validateShortcutConfig(prefs);
  assert.equal(dupRes.valid, false);
  assert.ok(dupRes.errors.some((e) => e.includes('Conflict')));

  const prefs2 = createDefaultShortcutPreferences();
  prefs2.actions.include = 'ctrl+w';
  const res2 = validateShortcutConfig(prefs2);
  assert.equal(res2.valid, false);
  assert.ok(res2.errors.some((e) => e.includes('reserved')));
});

test('label and reason hotkeys detect collisions with action hotkeys', () => {
  const prefs = createDefaultShortcutPreferences();
  prefs.labelHotkeys = { i: 'LLM' };
  const res = validateShortcutConfig(prefs);
  assert.equal(res.valid, false);
  assert.ok(res.errors.some((e) => e.includes('label:LLM')));
});

test('isEditableTarget protects inputs, textareas, selects, and contentEditable', () => {
  assert.equal(isEditableTarget({ tagName: 'INPUT' }), true);
  assert.equal(isEditableTarget({ tagName: 'TEXTAREA' }), true);
  assert.equal(isEditableTarget({ tagName: 'SELECT' }), true);
  assert.equal(isEditableTarget({ tagName: 'DIV', isContentEditable: true }), true);
  assert.equal(isEditableTarget({ tagName: 'DIV', getAttribute: () => 'textbox' }), true);
  assert.equal(isEditableTarget({ tagName: 'BODY' }), false);
});

test('normalizeKeyCombo and formatKeyboardEventCombo normalize combos consistently', () => {
  assert.equal(normalizeKeyCombo(' '), 'space');
  assert.equal(normalizeKeyCombo('Shift+/'), '?');
  assert.equal(formatKeyboardEventCombo({ key: 'I' }), 'i');
  assert.equal(formatKeyboardEventCombo({ key: '/', shiftKey: true }), '?');
  assert.equal(formatKeyboardEventCombo({ key: ' ' }), 'space');
});

test('memory fallback persists shortcuts when localStorage is unavailable', () => {
  const prefs = createDefaultShortcutPreferences();
  prefs.actions.include = 'a';
  saveLocalShortcutPreferences(prefs, 'test_key_isolated');
  const loaded = loadLocalShortcutPreferences('test_key_isolated');
  assert.equal(loaded.actions.include, 'a');
});
