/**
 * /projects/home — the Projects dashboard (AH-3, task 5130; AH-6, task 5367;
 * `navigation_shell.md` §4.6.7 and §4.6.9b, D253).
 *
 * The route draws the Projects page itself, so the dashboard keeps the
 * Projects app bar, its side navigation and, on a phone, its drawer. The page
 * shows `components/ProjectsHome.tsx` in its canvas while the address is this
 * route (`useAppHome`). The route keeps the access gate of `/projects`.
 */
export { default } from "../page";
