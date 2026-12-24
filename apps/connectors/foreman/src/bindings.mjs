// @ts-check
/**
 * The project of a folder (FORGE-7a, metorite_forge.md §4.2 `folders`): a label
 * that the person typed, and one project id. The report of the sync holds these
 * two and never the path. This file uses no network and starts nothing.
 */
import { LABEL_OK, WIRE } from './forge.mjs';
import { redact } from './connection.mjs';
import { realFolder } from './safety.mjs';
import { allowFolder, allowedFolders, bindings, clearOfForeman, commandFolders, ownProject, saveBindings, withLock } from './store.mjs';
import { uuid } from './watch.mjs';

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
 * A folder that holds the right to run commands itself keeps it, because a
 * binding is no choice about commands. A plain `foreman allow` still takes it away.
 *
 * A right that comes from a folder above is NOT copied: a copy would stay after
 * the person takes the right from that folder. The new entry gives files only.
 * @param {string} folder @param {{label:string,projectId:string,organizationId:string,commands?:boolean}} o
 */
export function bindFolder(folder, { label, projectId, organizationId, commands = false }) {
  return withLock(() => {
    const real = ownProject(clearOfForeman(realFolder(folder)));
    const allowed = allowedFolders();
    const rest = bindings().filter((b) => b.folder !== real && allowed.includes(b.folder));
    const here = rest.filter((b) => b.organizationId === organizationId);
    const twin = here.find((b) => b.label === label);
    if (twin) throw new Error(`The name "${label}" is the name of "${twin.folder}" already. Give another name after --label.`);
    if (here.length >= WIRE.FOLDERS_MAX) throw new Error(`Foreman can bind ${WIRE.FOLDERS_MAX} folders at most. Run foreman disallow on one of them first.`);
    const may = commands || commandFolders().includes(real);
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
