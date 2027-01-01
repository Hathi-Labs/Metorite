// @ts-check
/**
 * The one-time offer of the desktop entry (FORGE-W12, task 6153).
 * The first `foreman open` (or plain `foreman`) on a PC that has no entry asks, in the terminal:
 *   "Add Metorite Foreman to the Start menu and the desktop? (y/N)"
 * On yes it sets up the entry ONLY. The start at sign-in is a separate question with its own yes.
 * A "no" is kept in the Foreman home folder, so each question comes once. With --json, with no terminal,
 * or on a machine with no screen (a server), Foreman never asks.
 */
import path from 'node:path';
import { Stopped, readLine } from '../connect.mjs';
import { homeDir, readJson, writeJson } from '../store.mjs';
import { appStatus, hasScreen, installApp } from './desktop.mjs';

export const ENTRY_QUESTION = 'Add Metorite Foreman to the Start menu and the desktop? (y/N) ';
export const LOGIN_QUESTION = 'Start Foreman when you sign in? (y/N) ';
/** The answers that a person gave, also to the installer. */
export const memory = () => path.join(homeDir(), 'app-offer.json');

/**
 * Ask one question at the terminal. Only `y` or `yes` is a yes, so Ctrl+C and a closed terminal are a no.
 * It uses the reader of `connect.mjs`. With an own reader, Windows can lose the answer to the second question.
 * @param {string} question @param {any} [input] @param {any} [output] @returns {Promise<string>}
 */
export async function askAtTerminal(question, input = process.stdin, output = process.stdout) {
  try { return (await readLine(question, input, output)) ?? ''; } catch (e) { if (e instanceof Stopped) return ''; throw e; }
}

/**
 * @param {{json?:boolean,tty?:boolean,screen?:boolean,ask?:(q:string)=>Promise<string>,say?:(t:string)=>void,ctx?:any}} [o]
 * @returns {Promise<'skipped'|'asked'>}
 */
export async function offerApp({ json = false, tty = Boolean(process.stdin.isTTY && process.stdout.isTTY), screen = hasScreen(), ask = askAtTerminal, say = console.log, ctx } = {}) {
  if (json || !tty || !screen) return 'skipped';
  const st = appStatus(ctx);
  const kept = readJson(memory(), {}) || {};
  if (st.entry || kept.entry === 'no') return 'skipped';
  const yes = (a) => /^\s*y(es)?\s*$/i.test(String(a));
  if (!yes(await ask(ENTRY_QUESTION))) { writeJson(memory(), { ...kept, entry: 'no' }); return 'asked'; }
  installApp({ ...ctx, part: 'entry' });
  say('Added Metorite Foreman to the Start menu and the desktop.');
  if (!st.login && kept.login !== 'no') {
    if (yes(await ask(LOGIN_QUESTION))) { installApp({ ...ctx, part: 'login' }); say('Foreman now starts when you sign in.'); }
    else writeJson(memory(), { ...(readJson(memory(), {}) || {}), login: 'no' });
  }
  return 'asked';
}
