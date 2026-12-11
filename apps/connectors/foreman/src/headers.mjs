#!/usr/bin/env node
// @ts-check
/**
 * The header helper of one job. A coding CLI runs it when it connects to
 * Metorite, and it prints one JSON object with the sign-in header:
 *
 *   node headers.mjs <path of connection.json>
 *
 * No environment value names the file, because a project can set one. The CLI
 * says which address it connects to, and the helper gives the token for the
 * address of Metorite only. A refusal prints a bearer that is no token and
 * ends with code 0: with no header at all, a CLI can start a sign-in of its own.
 */
import path from 'node:path';
import { REFUSED_BEARER, loadToken, metoriteUrl } from './connection.mjs';

let bearer = REFUSED_BEARER;
try {
  const file = process.argv[2];
  if (file && path.isAbsolute(file) && process.env.CLAUDE_CODE_MCP_SERVER_URL === metoriteUrl()) bearer = loadToken(file, 8000); // the CLI waits 10 seconds
  else process.stderr.write('Foreman gives the sign-in to Metorite only.\n');
} catch {
  process.stderr.write('The saved sign-in of this machine did not open. Run: foreman connect\n');
}
process.stdout.write(`${JSON.stringify({ Authorization: `Bearer ${bearer}` })}\n`);
