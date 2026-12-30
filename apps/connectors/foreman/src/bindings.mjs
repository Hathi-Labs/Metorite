// @ts-check
/**
 * The project of a folder (FORGE-7a, metorite_forge.md §4.2 `folders`): a label
 * that the person typed, and one project id. The report of the sync holds these
 * two and never the path. This file uses no network and starts nothing.
 */
import path from 'node:path';
import { redact, savedOrganization, savedProject } from './connection.mjs';
import { realFolder } from './safety.mjs';
import { allowFolder, allowedFolders, bindings, clearOfForeman, commandFolders, ownProject, sameFolder, saveBindings, withLock } from './store.mjs';
import { uuid } from './watch.mjs';
import { LABEL_OK, WIRE } from './forge.mjs';
import { plain, shown } from './connect.mjs';

/** The short name that Metorite shows: the one that the folder has, or a free one from the name of the folder. @param {string} folder */
export function freeLabel(folder) {
  let real = folder;
  try { real = realFolder(folder); } catch { /* `foreman allow` says what is wrong, and the installer then asks again */ }
  const has = bindings().find((b) => b.folder === real);
  if (has && has.organizationId === savedOrganization()) return has.label; // an order that waits names it
  const used = new Set(bindings().map((b) => b.label));
  const base = path.basename(folder).trim().slice(0, WIRE.FOLDER_LABEL_MAX - 4).trim();
  const name = LABEL_OK(base) ? base : 'project';
  let label = name;
  for (let n = 2; used.has(label); n += 1) label = `${name} ${n}`;
  return label;
}

/**
 * The project for `--project saved`. A folder keeps the project that it has, because this call is no choice of a project.
 * A new folder gets the one of the setup code, else the one that each folder of this organization has.
 * @param {string} folder @returns {string}
 */
export function oneProject(folder) {
  const org = savedOrganization();
  const mine = bindings().filter((b) => b.organizationId === org);
  const used = new Set(mine.map((b) => b.projectId));
  const real = realFolder(folder);
  const id = mine.find((b) => b.folder === real)?.projectId ?? savedProject() ?? (used.size === 1 ? [...used][0] : null);
  if (!id) throw new Error('Foreman does not know which project this folder is for. In a terminal, run: foreman allow "<folder>" --project <project id> --label "<short name>"');
  return id;
}

/** The real path, for a question to the person. A name with a hidden character or a line break could change the words around it. @param {string} folder */
export function folderToShow(folder) {
  const real = realFolder(folder);
  if (/[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Zl}\p{Zp}]|\p{Zs}{3}/u.test(real)) throw new Error('The path of that folder holds a hidden character or a row of spaces, so Foreman cannot show it to you safely. Nothing changed. Give the folder another name.');
  return real;
}

/** The name of a project, for the question to the person. Metorite must give one. @param {{read:(name:string,args?:any)=>Promise<any>}} reader @param {string} projectId */
export async function projectName(reader, projectId) {
  const r = await reader.read('get_project', { project_id: projectId, compact: true });
  const name = shown(plain(r?.project?.name) ?? '', 80);
  if (!name) throw new Error('Metorite did not say the name of the project, so Foreman changed nothing. Try again in a minute.');
  return name;
}

/**
 * Check what the person typed, before any network call and any write.
 * @param {string} folder @param {{project?:unknown,label?:unknown}} o
 * @returns {{label:string,projectId:string}}
 */
export function checkBinding(folder, { project, label }) {
  const projectId = uuid(project);
  if (!projectId) throw new Error('Give the id of one project after --project. It is the long id with 4 dashes in the address of the project in Metorite.');
  const name = typeof label === 'string' ? label.trim() : '';
  if (!LABEL_OK(name) || redact(name) !== name) throw new Error(`Give a short name after --label: 1 to ${WIRE.FOLDER_LABEL_MAX} characters, with no "/" and no "\\".`);
  ownProject(clearOfForeman(realFolder(folder)));
  return { label: name, projectId };
}

/**
 * Allow a folder and save its project. A folder has one project, and a second
 * call replaces it. A label names one folder of an organization.
 *
 * With no choice in `commands`, a folder that holds the right to run commands itself keeps it, because a
 * binding alone is no choice about commands. `false` takes it away, as a plain `foreman allow` does.
 *
 * A right that comes from a folder above is NOT copied: a copy would stay after
 * the person takes the right from that folder. The new entry gives files only.
 * @param {string} folder @param {{label:string,projectId:string,organizationId:string,commands?:boolean,exact?:boolean}} o
 */
export function bindFolder(folder, { label, projectId, organizationId, commands, exact = false }) {
  return withLock(() => {
    const real = ownProject(clearOfForeman(realFolder(folder)));
    if (exact) sameFolder(folder, real);
    const allowed = allowedFolders();
    const rest = bindings().filter((b) => b.folder !== real && allowed.includes(b.folder));
    const here = rest.filter((b) => b.organizationId === organizationId);
    const twin = here.find((b) => b.label === label);
    if (twin) throw new Error(`The name "${label}" is the name of "${twin.folder}" already. Give another name after --label.`);
    if (here.length >= WIRE.FOLDERS_MAX) throw new Error(`Foreman can bind ${WIRE.FOLDERS_MAX} folders at most. Run foreman disallow on one of them first.`);
    const may = commands ?? commandFolders().includes(real);
    allowFolder(real, { commands: may });
    saveBindings([...rest, { folder: real, label, projectId, organizationId }]);
    return { folder: real, label, projectId, commands: may };
  });
}

/**
 * The folders of the sync for one organization, as `newForeman` takes them. A
 * folder that is not allowed now, or that another organization bound, is not there.
 * @param {string} organizationId
 */
export function boundFolders(organizationId) {
  const allowed = allowedFolders();
  return bindings().filter((b) => b.organizationId === organizationId && allowed.includes(b.folder))
    .map((b) => ({ label: b.label, projectId: b.projectId, path: b.folder }));
}
